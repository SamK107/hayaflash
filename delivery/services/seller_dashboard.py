from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import DecimalField, Prefetch, Q, Sum, Value
from django.db.models.functions import Coalesce

from delivery.models import Delivery
from delivery.services.delivery import (
    advance_delivery,
    cancelled_deliveries_q,
    ensure_deliveries_for_sale,
    live_deliveries_q,
)
from flash_sales.models import FlashSale
from orders.models import Order, OrderItem, OrderStatus


def _auto_sync_stale_deliveries(qs) -> None:
    """
    Corrige silencieusement les livraisons dont le statut est en retard sur la commande.
    Cas typique : vendeur a cliqué 'Livré et payé' dans Commandes avant que la sync
    automatique soit en place — la Delivery reste PENDING alors que l'Order est DELIVERED.
    """
    from django.utils import timezone

    now = timezone.now()

    stale_delivered = list(
        qs.filter(order__status=OrderStatus.DELIVERED).exclude(
            status=Delivery.Status.DELIVERED
        )
    )
    for d in stale_delivered:
        d.status = Delivery.Status.DELIVERED
        d.delivered_at = d.delivered_at or now
        # F-94 : on aligne le statut, jamais l'encaissement. Forcer
        # cod_collected = True effacait un impaye (« Livree · non encaissee »).
        d.save(update_fields=["status", "delivered_at", "updated_at"])

    stale_transit = list(
        qs.filter(order__status=OrderStatus.OUT_FOR_DELIVERY).exclude(
            status__in=[
                Delivery.Status.IN_TRANSIT,
                Delivery.Status.DELIVERED,
                Delivery.Status.FAILED,
            ]
        )
    )
    for d in stale_transit:
        d.status = Delivery.Status.IN_TRANSIT
        d.scheduled_at = d.scheduled_at or now
        d.save(update_fields=["status", "scheduled_at", "updated_at"])


_STATUS_SORT = {
    Delivery.Status.PENDING: 0,
    Delivery.Status.ASSIGNED: 1,
    Delivery.Status.IN_TRANSIT: 2,
    Delivery.Status.FAILED: 3,
    Delivery.Status.DELIVERED: 4,
}


def _tenant_deliveries(*, user, flash_sale_id: int, cancelled: bool = False):
    """Livraisons de la vente ; celles des commandes annulées seulement si demandé (F-99)."""
    return (
        Delivery.objects.filter(
            cancelled_deliveries_q() if cancelled else live_deliveries_q(),
            order__flash_sale_id=flash_sale_id,
            order__flash_sale__owner__user=user,
        )
        .select_related("order", "order__flash_sale")
        .prefetch_related(
            Prefetch(
                "order__items",
                queryset=OrderItem.objects.select_related("product"),
            )
        )
    )


def _get_owned_flash_sale(*, user, flash_sale_id: int) -> FlashSale | None:
    return FlashSale.objects.filter(pk=flash_sale_id, owner__user=user).first()


def resolve_delivery_dashboard_page(
    *,
    user,
    flash_sale_id: int | None,
) -> dict[str, Any]:
    flash_sales = (
        FlashSale.objects.filter(owner__user=user)
        .select_related("owner")
        .order_by("-created_at")[:20]
    )
    if flash_sale_id is None:
        return {
            "page_error": "Sélectionnez une vente flash pour voir les livraisons.",
            "flash_sale": None,
            "flash_sales": flash_sales,
            "selected_flash_sale_id": "",
            "can_view": False,
        }

    flash_sale = _get_owned_flash_sale(user=user, flash_sale_id=flash_sale_id)
    if flash_sale is None:
        return {
            "page_error": "Vente introuvable ou accès non autorisé.",
            "flash_sale": None,
            "flash_sales": flash_sales,
            "selected_flash_sale_id": str(flash_sale_id),
            "can_view": False,
        }

    return {
        "page_error": "",
        "flash_sale": flash_sale,
        "flash_sales": flash_sales,
        "selected_flash_sale_id": str(flash_sale_id),
        "can_view": True,
    }


def get_delivery_summary(*, user, flash_sale_id: int) -> dict[str, Any]:
    if _get_owned_flash_sale(user=user, flash_sale_id=flash_sale_id) is None:
        raise PermissionDenied("Vente flash introuvable ou inaccessible.")

    ensure_deliveries_for_sale(flash_sale_id)
    qs = _tenant_deliveries(user=user, flash_sale_id=flash_sale_id)
    _auto_sync_stale_deliveries(qs)
    pending = qs.filter(
        status__in=[Delivery.Status.PENDING, Delivery.Status.ASSIGNED]
    ).count()
    in_transit = qs.filter(status=Delivery.Status.IN_TRANSIT).count()
    delivered = qs.filter(status=Delivery.Status.DELIVERED).count()
    failed = qs.filter(status=Delivery.Status.FAILED).count()

    cod_agg = qs.aggregate(
        collected=Coalesce(
            Sum("cod_amount", filter=Q(cod_collected=True)),
            Value(Decimal("0")),
            output_field=DecimalField(max_digits=14, decimal_places=0),
        ),
        pending_total=Coalesce(
            Sum("cod_amount", filter=Q(cod_collected=False)),
            Value(Decimal("0")),
            output_field=DecimalField(max_digits=14, decimal_places=0),
        ),
    )

    return {
        "total_orders": qs.count(),
        "pending": pending,
        "in_transit": in_transit,
        "delivered": delivered,
        "failed": failed,
        "total_cod_pending": cod_agg["pending_total"] or Decimal("0"),
        "total_cod_collected": cod_agg["collected"] or Decimal("0"),
    }


def _action_flags(*, order: Order, delivery: Delivery) -> dict[str, bool]:
    if order.status == OrderStatus.CANCELLED:
        return {
            "can_confirm": False,
            "can_start_delivery": False,
            "can_mark_delivered": False,
            "can_mark_failed": False,
            "can_cancel_order": False,
        }
    # La confirmation et l'annulation se font dans Commandes (circuit unique) :
    # cette page ne fait avancer que la livraison.
    confirmed = order.status in (OrderStatus.CONFIRMED, OrderStatus.OUT_FOR_DELIVERY)
    return {
        "can_confirm": False,
        "can_start_delivery": order.status == OrderStatus.CONFIRMED
        and delivery.status in (Delivery.Status.PENDING, Delivery.Status.ASSIGNED),
        "can_mark_delivered": order.status == OrderStatus.OUT_FOR_DELIVERY
        and delivery.status == Delivery.Status.IN_TRANSIT,
        "can_mark_failed": confirmed
        and delivery.status
        in (
            Delivery.Status.PENDING,
            Delivery.Status.ASSIGNED,
            Delivery.Status.IN_TRANSIT,
        ),
        "can_cancel_order": False,
        "awaiting_confirmation": order.status == OrderStatus.PENDING,
    }


def _row_dict_from_delivery(delivery: Delivery) -> dict[str, Any]:
    order = delivery.order
    return {
        "delivery": delivery,
        "order": order,
        "customer_name": order.customer_name or "",
        "customer_phone": order.customer_phone or "",
        "address_text": delivery.address_text,
        "maps_url": delivery.get_maps_url(),
        "waze_url": delivery.get_waze_url(),
        "cod_amount": delivery.cod_amount,
        "cod_collected": delivery.cod_collected,
        "status": delivery.status,
        "is_cancelled": order.status == OrderStatus.CANCELLED,
        "status_label": (
            "Commande annulée"
            if order.status == OrderStatus.CANCELLED
            else delivery.get_status_display()
        ),
        "assigned_to": delivery.assigned_to or "",
        **_action_flags(order=order, delivery=delivery),
    }


def as_read_only_delivery_row(row: dict[str, Any]) -> dict[str, Any]:
    """Boutique suspendue : memes informations, aucune action proposee."""
    flags = (
        "can_confirm",
        "can_start_delivery",
        "can_mark_delivered",
        "can_mark_failed",
        "can_cancel_order",
        "awaiting_confirmation",
    )
    return {**row, **dict.fromkeys(flags, False)}


def _apply_status_filter(qs, status_filter: str | None):
    if not status_filter or status_filter == "all":
        return qs
    if status_filter == "pending":
        return qs.exclude(
            status__in=[
                Delivery.Status.IN_TRANSIT,
                Delivery.Status.DELIVERED,
                Delivery.Status.FAILED,
            ]
        )
    if status_filter == "in_transit":
        return qs.filter(status=Delivery.Status.IN_TRANSIT)
    if status_filter == "delivered":
        return qs.filter(status=Delivery.Status.DELIVERED)
    if status_filter == "failed":
        return qs.filter(status=Delivery.Status.FAILED)
    return qs


def list_delivery_rows(
    *,
    user,
    flash_sale_id: int,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    if _get_owned_flash_sale(user=user, flash_sale_id=flash_sale_id) is None:
        raise PermissionDenied("Vente flash introuvable ou inaccessible.")

    # Filtre « Annulées » : lecture seule, jamais mélangé aux autres filtres (F-99).
    cancelled_only = status_filter == "cancelled"
    ensure_deliveries_for_sale(flash_sale_id)
    base_qs = _tenant_deliveries(
        user=user, flash_sale_id=flash_sale_id, cancelled=cancelled_only
    )
    if not cancelled_only:
        _auto_sync_stale_deliveries(base_qs)
    qs = base_qs if cancelled_only else _apply_status_filter(base_qs, status_filter)
    deliveries = list(qs)
    deliveries.sort(
        key=lambda d: (
            _STATUS_SORT.get(d.status, 99),
            -d.created_at.timestamp(),
        )
    )
    return [_row_dict_from_delivery(d) for d in deliveries]


def get_delivery_row_context(*, user, delivery_id: UUID) -> dict[str, Any] | None:
    delivery = (
        Delivery.objects.filter(
            pk=delivery_id,
            order__flash_sale__owner__user=user,
        )
        .select_related("order", "order__flash_sale")
        .prefetch_related(
            Prefetch(
                "order__items",
                queryset=OrderItem.objects.select_related("product"),
            )
        )
        .first()
    )
    if delivery is None:
        return None
    return _row_dict_from_delivery(delivery)


def _parse_cod_collected(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        raise ValidationError(
            {"cod_collected": "Indiquez si le paiement à la livraison a été encaissé."}
        )
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def apply_delivery_action_from_form(
    *,
    user,
    delivery_id: UUID,
    action: str,
    form_data: dict[str, Any],
) -> Delivery:
    """Thin HTMX wrapper around ``advance_delivery()``."""
    if action in ("confirm", "cancel"):
        # Circuit unique : confirmer / annuler se fait dans Commandes.
        raise ValidationError("Confirme ou annule la commande depuis la page Commandes.")
    payload: dict[str, Any] = {}
    if action == "start_delivery":
        assigned = form_data.get("assigned_to")
        if not isinstance(assigned, str) or not assigned.strip():
            raise ValidationError({"assigned_to": "Indiquez le nom du livreur."})
        payload["assigned_to"] = assigned.strip()
    elif action == "mark_delivered":
        if "cod_collected" not in form_data:
            raise ValidationError(
                {"cod_collected": "Indiquez si le paiement à la livraison a été encaissé."}
            )
        payload["cod_collected"] = _parse_cod_collected(form_data.get("cod_collected"))

    delivery = advance_delivery(
        user=user,
        delivery_id=delivery_id,
        action=action,
        payload=payload,
    )
    delivery.refresh_from_db()
    return delivery
