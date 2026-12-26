"""Commandes suivies du grossiste : « Livré et payé » et « Pas livré » (spec §15.1, §15.2).

Cloisonnement : uniquement les lignes portant sur SES produits importes ; jamais le code a
4 chiffres de la cliente, jamais les autres produits ni les autres clientes du revendeur.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import distributor_required
from orders.models import Order
from orders.services import client_confirmation

from .models import DistribSettlement, ImportedProduct
from .services import dashboard
from .services.commission import is_house_line
from .services import settlement as settlement_service

S = DistribSettlement.Status

STATUS_FILTERS = [("", "Toutes")] + [
    (S.ORDERED, "Commandées"),
    (S.IN_DELIVERY, "En livraison"),
    (S.DELIVERED_BY_SHOP, "Livrées"),
    (S.PAID_CONFIRMED, "Livrées et payées"),
    (S.NOT_DELIVERED, "Pas livrées"),
    (S.CANCELLED, "Annulées"),
]


def _text(exc: ValidationError) -> str:
    return " ".join(exc.messages)


def auto_confirm_info(line: DistribSettlement, now) -> dict:
    """Compte a rebours visible des trois parties (§15.1)."""
    if line.status not in settlement_service.OPEN_STATUSES:
        return {"kind": "none"}
    if line.auto_confirm_at is None:
        return {"kind": "waiting"}  # « Démarre à la confirmation »
    seconds = (line.auto_confirm_at - now).total_seconds()
    return {
        "kind": "running",
        "hours": max(0, int(seconds // 3600) + (1 if seconds % 3600 else 0)),
        "label": dashboard.format_remaining(seconds),
        "until": int(line.auto_confirm_at.timestamp()),
    }


def _line(request, pk: int) -> DistribSettlement:
    return get_object_or_404(
        DistribSettlement.objects.select_related("distributor__user"), pk=pk, distributor=request.distributor
    )


def _confirmation(request, line: DistribSettlement, own_products: set[int]) -> dict | None:
    """SPEC_06 : la demande de confirmation part du grossiste (lecture seule des commandes, R1).

    Pas de lien si la commande contient d'autres produits que les siens (cloisonnement).
    """
    found = client_confirmation.badge(line.order)
    if found is None:
        return None
    send_url = ""
    if all(item.product_id in own_products for item in line.order.items.all()):
        send_url = client_confirmation.send_request_url(line.order, request.build_absolute_uri)
    return {**found, "send_url": send_url}


def _orders_context(request) -> dict:
    distributor = request.distributor
    status = request.GET.get("statut", "")
    invite_id = request.GET.get("revendeur", "")
    lines = DistribSettlement.objects.filter(distributor=distributor).select_related(
        "invite",
        "order",
        "order__delivery",
        "order__flash_sale__owner__user",
        "imported_product__wholesale_product",
        "imported_product__product__owner",
    ).prefetch_related("order__items")
    if status in {value for value, _ in DistribSettlement.Status.choices}:
        lines = lines.filter(status=status)
    if invite_id.isdigit():
        lines = lines.filter(invite_id=int(invite_id))
    enabled = client_confirmation.confirmation_enabled()
    follow_up = enabled and request.GET.get("relance") == "1"
    if follow_up:  # SPEC_06 : filtre « À relancer »
        lines = lines.filter(order__in=Order.service_objects.filter(client_confirmation.follow_up_q()))
    now = timezone.now()
    rows = []
    own_products = set(
        ImportedProduct.objects.filter(wholesale_product__distributor=distributor).values_list(
            "product_id", flat=True
        )
    )
    show_note = settings.DISTRIB_CLIENT_NOTE_ENABLED
    commission_v2 = settings.DISTRIB_COMMISSION_V2_ENABLED
    for line in lines[:100]:
        delivery = getattr(line.order, "delivery", None)
        rows.append(
            {
                "line": line,
                "countdown": auto_confirm_info(line, now),
                "address": delivery.address_text if delivery else "",
                "note": delivery.delivery_notes.strip() if show_note and delivery else "",
                "house_shop": commission_v2 and is_house_line(line),
                "can_act": line.status in settlement_service.OPEN_STATUSES,
                "confirmation": _confirmation(request, line, own_products),
            }
        )
    return {
        "distributor": distributor,
        "client_confirmation_enabled": enabled,
        "commission_v2": commission_v2,
        "follow_up": follow_up,
        "rows": rows,
        "status": status,
        "invite_id": invite_id,
        "status_filters": STATUS_FILTERS,
        "invites": distributor.invites.all(),
        "reasons": DistribSettlement.NotDeliveredReason.choices,
        "other_reason": DistribSettlement.NotDeliveredReason.OTHER,
        "query": request.GET.urlencode(),
    }


@distributor_required
def orders_list(request):
    return render(request, "distrib/orders.html", _orders_context(request))


@distributor_required
def orders_fragment(request):
    """Liste rafraichie par HTMX toutes les 30 s (sauf si un formulaire est en cours de saisie)."""
    response = render(request, "distrib/_orders_live.html", _orders_context(request))
    response["Cache-Control"] = "private, no-store"
    return response


@distributor_required
@require_POST
def order_confirm(request, pk: int):
    line = _line(request, pk)
    try:
        _, changed = settlement_service.distributor_confirm(line, request.user)
    except ValidationError as exc:
        messages.error(request, _text(exc))
    else:
        messages.success(request, "Livraison confirmée." if changed else "Déjà confirmée.")
    return redirect("distrib:orders")


@distributor_required
@require_POST
def order_not_delivered(request, pk: int):
    line = _line(request, pk)
    try:
        reason = request.POST.get("reason", "")
        # Aucune saisie libre hors motif « Autre » : la precision n'est lue que dans ce cas.
        note = request.POST.get("note", "") if reason == DistribSettlement.NotDeliveredReason.OTHER else ""
        settlement_service.declare_not_delivered(line, request.user, reason=reason, note=note)
    except ValidationError as exc:
        messages.error(request, _text(exc))
    else:
        messages.success(request, "« Pas livré » enregistré. La commande de la boutique n'est pas modifiée.")
    return redirect("distrib:orders")
