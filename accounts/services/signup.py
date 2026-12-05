"""Nouvelles inscriptions de boutiques : origine, journal d'audit et alerte à l'équipe.

Rien ici ne doit faire échouer une inscription : chaque accès à la base est sous point
de sauvegarde (indispensable sous PostgreSQL, la transaction du compte reste utilisable)
et les journaux ne portent ni numéro de téléphone ni mot de passe.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile, SignupOrigin
from analytics.services.share_links import absolute_url
from core.models import audit

logger = logging.getLogger(__name__)

ORIGIN_BY_REFERRAL_SOURCE = {"code": SignupOrigin.PARTNER_CODE, "link": SignupOrigin.PARTNER_LINK}
# Vraies inscriptions, a prendre en charge. « team » et « unknown » sont exclues.
PROSPECT_ORIGINS = (
    SignupOrigin.DIRECT,
    SignupOrigin.PARTNER_LINK,
    SignupOrigin.PARTNER_CODE,
    SignupOrigin.RESELLER_INVITE,
)
SIGNUP_WINDOW_DAYS = 7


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


def _send_team_alert(seller_id: int, shop_url: str) -> None:
    from accounts.tasks import notify_team_new_signup

    try:
        # retry=False : un Redis arrete ne doit pas faire attendre la vendeuse.
        notify_team_new_signup.apply_async(args=[seller_id, shop_url], retry=False)
    except Exception as exc:
        logger.error("Alerte inscription non mise en file (%s) boutique=%s", type(exc).__name__, seller_id)


def schedule_team_alert(seller: SellerProfile, *, request) -> None:
    """Programme l'e-mail à l'équipe après le commit du compte. Ne lève jamais."""
    if not getattr(settings, "TEAM_ALERT_EMAILS", []):
        return
    try:
        # HAYAFLASH_PUBLIC_BASE_URL s'il est renseigne, sinon l'hote de l'inscription.
        shop_url = absolute_url(request, reverse("platform_admin_shop_report", args=[seller.pk]))
        transaction.on_commit(lambda: _send_team_alert(seller.pk, shop_url))
    except Exception as exc:
        logger.error("Alerte inscription non programmee (%s) boutique=%s", type(exc).__name__, seller.pk)


def to_handle_q() -> Q:
    """Boutiques à prendre en charge, sans limite d'ancienneté."""
    return Q(signup_origin__in=PROSPECT_ORIGINS, handled_at__isnull=True)


def signup_summary(*, now=None) -> dict:
    """Chiffres de la tuile « Nouvelles inscriptions » du pilotage."""
    since = (now or timezone.now()) - timedelta(days=SIGNUP_WINDOW_DAYS)
    counts = dict(
        SellerProfile.objects.filter(created_at__gte=since, signup_origin__in=PROSPECT_ORIGINS)
        .values_list("signup_origin")
        .annotate(n=Count("pk"))
        .order_by()
    )
    return {
        "total": sum(counts.values()),
        "by_origin": [{"key": o.value, "label": o.label, "count": counts.get(o.value, 0)} for o in PROSPECT_ORIGINS],
        "to_handle": SellerProfile.objects.filter(to_handle_q()).count(),
    }


def mark_handled(sellers, *, actor, request=None) -> int:
    """Date la prise en charge des boutiques non encore traitées ; rejouable sans effet."""
    done = 0
    for seller in sellers:
        with transaction.atomic():
            updated = SellerProfile.objects.filter(pk=seller.pk, handled_at__isnull=True).update(
                handled_at=timezone.now()
            )
            if not updated:
                continue
            audit(
                "seller.handled",
                entity_type="SellerProfile",
                entity_id=seller.pk,
                actor=actor,
                request=request,
                seller_code=seller.seller_code,
                origin=seller.signup_origin,
            )
        done += 1
    return done
