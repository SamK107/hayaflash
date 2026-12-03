"""Annulation par l'equipe d'une commande en attente, avec restitution du stock (Q7).

Changer le statut a la main dans l'admin ne rend aucun stock : ce service est le seul chemin
d'annulation cote equipe. Le stock a rendre se deduit des mouvements de la commande
(``release_order_stock``) et la commande est verrouillee : jamais deux restitutions, y compris
face a l'expiration automatique a 48 h.
"""

from __future__ import annotations

from django.db import transaction

from core.models import AuditLog
from orders.models import Order, OrderStatus
from orders.services.dashboard import invalidate_seller_kpi_cache
from orders.services.stock_release import release_order_stock

MAX_REASON_LENGTH = 300
ADMIN_CANCEL_ACTION = "order.cancelled_by_admin"
ADMIN_CANCEL_NOTE = "Annulation par l'équipe HayaFlash"


class AdminCancelError(ValueError):
    """Refus metier : message destine a l'equipe."""


def cancel_pending_order(order_id: int, *, actor, reason: str, ip: str | None = None) -> dict[int, int]:
    """Annule la commande « En attente » ``order_id`` ; retourne {product_id: quantite rendue}."""
    reason = (reason or "").strip()
    if not reason:
        raise AdminCancelError("Le motif est obligatoire.")
    if len(reason) > MAX_REASON_LENGTH:
        raise AdminCancelError(f"Le motif ne dépasse pas {MAX_REASON_LENGTH} caractères.")

    with transaction.atomic():
        order = (
            Order.service_objects.select_for_update(of=("self",))
            .select_related("flash_sale__owner__user")
            .filter(pk=order_id)
            .first()
        )
        if order is None:
            raise AdminCancelError("Commande introuvable.")
        if order.status != OrderStatus.PENDING:
            raise AdminCancelError(
                f"Seule une commande « En attente » peut être annulée ici (statut : {order.get_status_display()})."
            )
        released = release_order_stock(order, ADMIN_CANCEL_NOTE)
        order.status = OrderStatus.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        AuditLog.objects.create(
            actor=actor if getattr(actor, "pk", None) else None,
            action=ADMIN_CANCEL_ACTION,
            entity_type="Order",
            entity_id=order.pk,
            metadata={
                "reason": reason,
                "flash_sale_id": order.flash_sale_id,
                "stock_released": {str(pid): qty for pid, qty in released.items()},
            },
            ip_address=ip,
        )

    if order.flash_sale_id:
        invalidate_seller_kpi_cache(order.flash_sale.owner.user)
    return released
