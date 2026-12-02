"""Expiration des commandes jamais confirmées (F-59).

``create_order`` réserve le stock dès la création d'une commande (statut
« En attente »). Sans suite, un client — ou un bot — peut vider une vente sans
jamais être livré. Toute commande restée en attente plus de
``settings.ORDER_PENDING_EXPIRY_HOURS`` heures passe en « Annulé » et rend son
stock, une seule fois.

La quantité à rendre se déduit des mouvements de stock de la commande
(réservations moins libérations déjà faites), pas des lignes : c'est ce qui rend
la tâche rejouable sans double retour, et sans effet sur une commande ancienne
qui n'aurait jamais réservé de stock.

Boutique suspendue : ses commandes en attente ne sont pas annulées (elle ne peut
plus les confirmer). À la réactivation, un délai complet repart de l'entrée
``shop.reactivated`` du journal d'audit.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.services.suspension import REACTIVATE_ACTION
from core.models import AuditLog, audit
from orders.models import Order, OrderStatus
from orders.services.dashboard import invalidate_seller_kpi_cache
from orders.services.stock_release import release_order_stock

logger = logging.getLogger(__name__)

EXPIRY_NOTE = "Expiration automatique : commande jamais confirmée"


def _expirable_orders(cutoff: datetime):
    """En attente depuis avant ``cutoff``, hors boutiques suspendues ou tout juste réactivées."""
    recently_reactivated = AuditLog.objects.filter(
        action=REACTIVATE_ACTION, entity_type="SellerProfile", timestamp__gte=cutoff
    ).values("entity_id")
    return (
        Order.service_objects.filter(status=OrderStatus.PENDING, created_at__lt=cutoff)
        .exclude(flash_sale__owner__is_active=False)
        .exclude(flash_sale__owner_id__in=recently_reactivated)
    )


def _candidate_ids(cutoff: datetime) -> list[int]:
    return list(_expirable_orders(cutoff).order_by("created_at").values_list("pk", flat=True))


def _expire_one(order_id: int, cutoff: datetime) -> Order | None:
    """Annule une commande et rend son stock, sous verrou. None si plus éligible."""
    with transaction.atomic():
        # Relecture sous verrou : une commande confirmée (ou déjà expirée) entre la
        # sélection et ici n'est plus PENDING et n'est pas touchée.
        # La suspension est revérifiée ici aussi.
        order = (
            _expirable_orders(cutoff)
            .select_for_update(of=("self",))
            .select_related("flash_sale__owner__user")
            .filter(pk=order_id)
            .first()
        )
        if order is None:
            return None

        released = release_order_stock(order, EXPIRY_NOTE)

        order.status = OrderStatus.CANCELLED
        order.save(update_fields=["status", "updated_at"])
        audit(
            "order.expired",
            entity_type="Order",
            entity_id=order.pk,
            flash_sale_id=order.flash_sale_id,
            expiry_hours=settings.ORDER_PENDING_EXPIRY_HOURS,
            stock_released={str(pid): qty for pid, qty in released.items()},
        )
        return order


def expire_pending_orders(*, now: datetime | None = None) -> int:
    """Expire les commandes en attente depuis plus de 48 h. Retourne leur nombre."""
    now = now or timezone.now()
    cutoff = now - timedelta(hours=settings.ORDER_PENDING_EXPIRY_HOURS)
    expired = 0
    sellers: dict[int, object] = {}
    for order_id in _candidate_ids(cutoff):
        try:
            order = _expire_one(order_id, cutoff)
        except Exception:
            logger.exception("Expiration de la commande %s impossible", order_id)
            continue
        if order is None:
            continue
        expired += 1
        if order.flash_sale_id:
            user = order.flash_sale.owner.user
            sellers[user.pk] = user
    for user in sellers.values():
        invalidate_seller_kpi_cache(user)
    if expired:
        logger.info("expire_pending_orders : %d commande(s) expirée(s)", expired)
    return expired
