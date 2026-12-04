"""Tâches Celery de l'app accounts."""

from __future__ import annotations

import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from accounts.models import SellerProfile

logger = logging.getLogger(__name__)


def _one_line(value: str) -> str:
    return " ".join((value or "").split())


@shared_task(name="accounts.notify_team_new_signup", ignore_result=True)
def notify_team_new_signup(seller_id: int, shop_url: str) -> None:
    """Un e-mail à l'équipe par inscription. Ni téléphone ni mot de passe ; ne lève jamais.

    Pas de nouvel essai : la tuile « Nouvelles inscriptions » reste la source de vérité.
    """
    recipients = getattr(settings, "TEAM_ALERT_EMAILS", [])
    if not recipients:
        return
    try:
        seller = SellerProfile.objects.select_related("referral__partner").get(pk=seller_id)
        name = _one_line(seller.business_name) or seller.seller_code
        lines = [
            f"Nom commercial : {name}",
            f"Code boutique : {seller.seller_code}",
            f"Origine : {seller.get_signup_origin_display()}",
        ]
        referral = getattr(seller, "referral", None)
        if referral is not None:
            lines.append(f"Partenaire : {_one_line(referral.partner.name)}")
        lines.append(f"Date : {timezone.localtime(seller.created_at):%d/%m/%Y %H:%M}")
        lines.append(f"Fiche : {shop_url}")
        send_mail(
            f"Nouvelle inscription HayaFlash : {name}",
            "\n".join(lines) + "\n",
            None,
            recipients,
        )
    except Exception as exc:
        # Type seul : le message d'une erreur SMTP contient les adresses.
        logger.error("Alerte inscription non envoyee (%s) boutique=%s", type(exc).__name__, seller_id)
