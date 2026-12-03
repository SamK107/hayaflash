"""Prolongation de l'abonnement a la reactivation d'une boutique suspendue (Q8).

Pendant une suspension la vendeuse ne peut ni vendre ni acheter d'abonnement : la duree perdue est
ajoutee a l'echeance. Les dates viennent du journal d'audit (``shop.suspended`` puis
``shop.reactivated``). Une suspension n'est comptee qu'une fois (``suspension_log_id``).

Seul un abonnement ACTIF au moment de la reactivation est prolonge : plan payant, echeance a venir,
abonnement anterieur a la suspension. Un abonnement echu pendant la suspension n'est pas traite
(question ouverte Q4, docs/specs/C_SPEC.md).
"""

from __future__ import annotations

from datetime import datetime

from accounts.models import SellerProfile
from core.models import AuditLog
from subscriptions.models import Plan, Subscription

EXTENSION_ACTION = "subscription.extended_after_suspension"
_SUSPEND_ACTION = "shop.suspended"


def extend_after_suspension(shop: SellerProfile, *, reactivation_log: AuditLog) -> datetime | None:
    """Retourne la nouvelle echeance, ou None si rien n'est prolonge.

    A appeler dans la transaction de reactivation, la boutique etant verrouillee.
    """
    history = AuditLog.objects.filter(entity_type="SellerProfile", entity_id=shop.pk)
    suspension = (
        history.filter(action=_SUSPEND_ACTION, pk__lt=reactivation_log.pk).order_by("-pk").first()
    )
    if suspension is None:
        return None
    if history.filter(action=EXTENSION_ACTION, metadata__suspension_log_id=suspension.pk).exists():
        return None

    now = reactivation_log.timestamp
    duration = now - suspension.timestamp
    subscription = Subscription.objects.select_for_update().filter(seller=shop).first()
    if (
        duration.total_seconds() <= 0
        or subscription is None
        or subscription.plan == Plan.FREE
        or subscription.expires_at is None
        or subscription.expires_at <= now
        or subscription.created_at > suspension.timestamp
    ):
        return None

    previous = subscription.expires_at
    subscription.expires_at = previous + duration
    subscription.save(update_fields=["expires_at", "updated_at"])
    AuditLog.objects.create(
        actor=reactivation_log.actor,
        action=EXTENSION_ACTION,
        entity_type="SellerProfile",
        entity_id=shop.pk,
        metadata={
            "suspension_log_id": suspension.pk,
            "seconds": int(duration.total_seconds()),
            "previous_expires_at": previous.isoformat(),
            "new_expires_at": subscription.expires_at.isoformat(),
        },
    )
    return subscription.expires_at
