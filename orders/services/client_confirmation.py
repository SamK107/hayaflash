"""Confirmation de la commande par la cliente (SPEC_06 F1).

Axe independant de ``OrderStatus`` : la confirmation de la cliente ne remplace pas la
confirmation de stock par la vendeuse (R-C1). ``""`` = commande sans demande de
confirmation (anterieure, ou fonction coupee).
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Iterable
from datetime import datetime, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.services.payment_number import payment_number_for
from core.models import audit
from orders.models import ClientConfirmationSettings, Order, OrderStatus
from orders.services.dashboard import invalidate_seller_kpi_cache

logger = logging.getLogger(__name__)

TOKEN_BYTES = 32


def confirmation_enabled() -> bool:
    return bool(getattr(settings, "CLIENT_CONFIRMATION_ENABLED", False))


def auto_cancel_enabled() -> bool:
    return bool(getattr(settings, "CLIENT_CONFIRMATION_AUTO_CANCEL", False))


def confirmation_delay() -> timedelta:
    """Delai regle dans l'admin (D2) ; 120 minutes si absent ou illisible."""
    default = timedelta(minutes=ClientConfirmationSettings.DEFAULT_DELAY_MINUTES)
    try:
        with transaction.atomic():
            row = ClientConfirmationSettings.objects.filter(pk=ClientConfirmationSettings.SINGLETON_PK).first()
    except Exception:
        logger.exception("Delai de confirmation illisible : valeur par defaut.")
        return default
    return timedelta(minutes=row.delay_minutes) if row and row.delay_minutes else default


def _apply(order: Order, fields: dict) -> None:
    Order.service_objects.filter(pk=order.pk).update(**fields)
    for name, value in fields.items():
        setattr(order, name, value)


def prepare_new_order(order: Order, product_ids: Iterable[int]) -> None:
    """Pose le numero de paiement fige (D3) et la demande de confirmation. Ne leve jamais.

    Appelee dans la transaction de ``create_order`` : chaque etape a son point de
    sauvegarde, une panne ici ne doit jamais faire echouer la commande.
    """
    try:
        with transaction.atomic():
            number = payment_number_for(order.flash_sale.owner, product_ids)
            if number.phone:
                _apply(order, {"payment_phone_snapshot": number.phone})
    except Exception:
        logger.exception("Numero de paiement non fige pour la commande %s", order.pk)
    if not confirmation_enabled():
        return
    try:
        with transaction.atomic():
            _apply(
                order,
                {
                    "client_confirmation": Order.ClientConfirmation.AWAITING,
                    "client_confirmation_token": secrets.token_urlsafe(TOKEN_BYTES),
                    "client_confirmation_deadline": timezone.now() + confirmation_delay(),
                },
            )
    except Exception:
        logger.exception("Demande de confirmation non creee pour la commande %s", order.pk)


# ── Reponse de la cliente et echeance ────────────────────────────────────────

CANCEL_AFTER_CONFIRMATION_MESSAGE = "Cette commande est déjà confirmée : elle ne peut plus être annulée ici."
EXPIRY_NOTE = "Délai de confirmation dépassé"
DECLINE_NOTE = "Annulation par la cliente"

OPEN_STATES = (Order.ClientConfirmation.AWAITING, Order.ClientConfirmation.EXPIRED)
CONFIRMABLE_STATUSES = (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.OUT_FOR_DELIVERY)
FOLLOW_UP_STATUSES = (OrderStatus.PENDING, OrderStatus.CONFIRMED)


def can_confirm(order: Order) -> bool:
    """Une reponse tardive reste acceptee tant que la commande est ouverte."""
    return order.client_confirmation in OPEN_STATES and order.status in CONFIRMABLE_STATUSES


def can_decline(order: Order) -> bool:
    from delivery.services.delivery import is_cancellable

    return order.client_confirmation in OPEN_STATES and is_cancellable(order, getattr(order, "delivery", None))


def effective_state(order: Order, *, now: datetime | None = None) -> str:
    """Etat affiche : « en attente » dont l'echeance est passee = « delai depasse »,
    sans attendre la tache planifiee."""
    state = order.client_confirmation
    deadline = order.client_confirmation_deadline
    if state == Order.ClientConfirmation.AWAITING and deadline and deadline <= (now or timezone.now()):
        return Order.ClientConfirmation.EXPIRED
    return state


def _locked(order_id: int) -> tuple[Order, object | None]:
    """Verrouille la livraison puis la commande (meme ordre que ``advance_delivery``)."""
    from delivery.models import Delivery

    delivery = Delivery.objects.select_for_update(of=("self",)).filter(order_id=order_id).first()
    order = Order.service_objects.select_for_update().get(pk=order_id)
    return order, delivery


def _invalidate(order_id: int) -> None:
    order = Order.service_objects.select_related("flash_sale__owner__user").get(pk=order_id)
    if order.flash_sale_id:
        invalidate_seller_kpi_cache(order.flash_sale.owner.user)


def confirm_by_client(order_id: int) -> bool:
    """« Oui, je confirme ». Ne touche pas au statut de la commande (R-C1). Idempotent."""
    with transaction.atomic():
        order, _ = _locked(order_id)
        if not can_confirm(order):
            return False
        order.client_confirmation = Order.ClientConfirmation.CONFIRMED
        order.client_confirmed_at = timezone.now()
        order.save(update_fields=["client_confirmation", "client_confirmed_at", "updated_at"])
        audit(
            "order.confirmed_by_client",
            entity_type="Order",
            entity_id=order.pk,
            flash_sale_id=order.flash_sale_id,
        )
    _invalidate(order_id)
    return True


def decline_by_client(order_id: int) -> bool:
    """Annulation par la cliente : memes conditions et meme remise en stock que la vendeuse (R-C2).

    Aucune ``UnhonoredOrder`` (D1, R-C4). Leve ``ValidationError`` si ce n'est plus possible.
    """
    from delivery.services.delivery import cancel_open_order

    with transaction.atomic():
        order, delivery = _locked(order_id)
        if order.client_confirmation == Order.ClientConfirmation.DECLINED:
            return False
        if order.client_confirmation not in OPEN_STATES:
            raise ValidationError(CANCEL_AFTER_CONFIRMATION_MESSAGE)
        order.client_confirmation = Order.ClientConfirmation.DECLINED
        cancel_open_order(order, delivery, stock_note=DECLINE_NOTE, audit_action="order.cancelled_by_client")
        order.save(update_fields=["client_confirmation", "updated_at"])
    _invalidate(order_id)
    return True


def _expire_one(order_id: int, now: datetime) -> bool:
    from delivery.services.delivery import cancel_open_order, is_cancellable

    with transaction.atomic():
        order, delivery = _locked(order_id)
        if (
            order.client_confirmation != Order.ClientConfirmation.AWAITING
            or order.status not in FOLLOW_UP_STATUSES
            or order.client_confirmation_deadline is None
            or order.client_confirmation_deadline > now
        ):
            return False
        order.client_confirmation = Order.ClientConfirmation.EXPIRED
        order.save(update_fields=["client_confirmation", "updated_at"])
        # D4 : annulation seulement si le drapeau le demande, et jamais pour une
        # boutique suspendue (elle ne peut plus agir sur ses commandes).
        if (
            auto_cancel_enabled()
            and order.flash_sale_id
            and order.flash_sale.owner.is_active
            and is_cancellable(order, delivery)
        ):
            cancel_open_order(order, delivery, stock_note=EXPIRY_NOTE, audit_action="order.confirmation_expired")
    _invalidate(order_id)
    return True


def expire_client_confirmations(*, now: datetime | None = None) -> int:
    """Passe en « delai depasse » les demandes echues. Sans effet si la fonction est coupee."""
    if not confirmation_enabled():
        return 0
    now = now or timezone.now()
    ids = list(
        Order.service_objects.filter(
            client_confirmation=Order.ClientConfirmation.AWAITING,
            client_confirmation_deadline__lte=now,
            status__in=FOLLOW_UP_STATUSES,
        ).values_list("pk", flat=True)
    )
    done = 0
    for order_id in ids:
        try:
            done += _expire_one(order_id, now)
        except Exception:
            logger.exception("Echeance de confirmation impossible pour la commande %s", order_id)
    return done
