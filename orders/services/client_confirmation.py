"""Confirmation de la commande par la cliente (SPEC_06 F1).

Axe independant de ``OrderStatus`` : la confirmation de la cliente ne remplace pas la
confirmation de stock par la vendeuse (R-C1). ``""`` = commande sans demande de
confirmation (anterieure, ou fonction coupee).
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Iterable
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.services.payment_number import payment_number_for
from orders.models import ClientConfirmationSettings, Order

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
