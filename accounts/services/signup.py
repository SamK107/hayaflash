"""Nouvelles inscriptions de boutiques : origine et journal d'audit.

Rien ici ne doit faire échouer une inscription : chaque accès à la base est sous point
de sauvegarde (indispensable sous PostgreSQL, la transaction du compte reste utilisable)
et les journaux ne portent ni numéro de téléphone ni mot de passe.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction

from accounts.models import SellerProfile, SignupOrigin
from core.models import audit

logger = logging.getLogger(__name__)

ORIGIN_BY_REFERRAL_SOURCE = {"code": SignupOrigin.PARTNER_CODE, "link": SignupOrigin.PARTNER_LINK}


def _has_pending_invite(phone: str) -> bool:
    if not getattr(settings, "DISTRIB_ENABLED", False) or not phone:
        return False
    from distrib.models import ResellerInvite

    return ResellerInvite.objects.filter(
        phone=phone, status=ResellerInvite.Status.INVITED, distributor__is_active=True
    ).exists()


def resolve_signup_origin(*, referral, phone: str) -> str:
    """Origine d'une inscription publique : parrainage, sinon invitation, sinon directe."""
    if referral is not None and referral.source in ORIGIN_BY_REFERRAL_SOURCE:
        return ORIGIN_BY_REFERRAL_SOURCE[referral.source]
    try:
        with transaction.atomic():
            if _has_pending_invite(phone):
                return SignupOrigin.RESELLER_INVITE
    except Exception as exc:
        # « direct » plutôt que « inconnue » : la boutique reste à prendre en charge.
        logger.error("Recherche d'invitation grossiste echouee (%s)", type(exc).__name__)
    return SignupOrigin.DIRECT


def record_signup(seller: SellerProfile, *, referral, request) -> None:
    """Pose l'origine puis écrit ``seller.registered``. Ne lève jamais."""
    origin = resolve_signup_origin(referral=referral, phone=seller.user.phone)
    try:
        with transaction.atomic():
            SellerProfile.objects.filter(pk=seller.pk).update(signup_origin=origin)
        seller.signup_origin = origin
    except Exception as exc:
        logger.error("Origine non enregistree (%s) boutique=%s", type(exc).__name__, seller.pk)

    metadata = {
        "seller_code": seller.seller_code,
        "business_name": seller.business_name,
        "origin": str(seller.signup_origin),
    }
    if referral is not None:
        metadata["partner_id"] = referral.partner_id
    try:
        with transaction.atomic():
            audit(
                "seller.registered",
                entity_type="SellerProfile",
                entity_id=seller.pk,
                actor=seller.user,
                request=request,
                **metadata,
            )
    except Exception as exc:
        logger.error("Audit d'inscription non ecrit (%s) boutique=%s", type(exc).__name__, seller.pk)
