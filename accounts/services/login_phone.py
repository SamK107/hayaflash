"""Changement du numero de connexion, par l'administration seulement (SPEC_06 F3.4).

La verification d'identite se fait hors plateforme. L'historique est rattache par cles
primaires : il suit le compte (audit A2).
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from accounts.models import phone_validator
from accounts.services.payment_number import mask_phone
from core.models import audit

CHANGE_ACTION = "account.login_phone_changed"
TAKEN_MESSAGE = "Ce numéro est déjà utilisé par un autre compte."


def _pending_invite_warnings(old_phone: str) -> list[str]:
    from distrib.models import ResellerInvite

    names = ResellerInvite.objects.filter(
        phone=old_phone, status=ResellerInvite.Status.INVITED
    ).values_list("distributor__business_name", flat=True)
    return [
        f"Invitation en attente du grossiste « {name} » sur l'ancien numéro : "
        "elle n'est plus accessible, demandez au grossiste d'inviter le nouveau numéro."
        for name in names
    ]


def change_login_phone(user, new_phone: str, *, actor, reason: str, ip: str | None = None) -> list[str]:
    """Change ``user.phone`` et le trace. Retourne les avertissements a traiter a la main."""
    User = get_user_model()
    if not getattr(actor, "is_staff", False):
        raise PermissionDenied("Réservé à l'équipe HayaFlash.")
    if (user.is_staff or user.is_superuser) and not actor.is_superuser:
        raise PermissionDenied("Seul un superutilisateur peut changer le numéro d'un compte de l'équipe.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Le motif est obligatoire.")
    phone = User.objects.normalize_phone(new_phone or "")
    if not phone.startswith("+"):
        raise ValidationError("Indiquez le numéro avec l'indicatif du pays (ex. +223…).")
    try:
        phone_validator(phone)
    except ValidationError:
        raise ValidationError("Numéro de téléphone invalide.") from None
    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        old = locked.phone
        if phone == old:
            raise ValidationError("C'est déjà le numéro de ce compte.")
        if User.objects.filter(phone=phone).exclude(pk=locked.pk).exists():
            raise ValidationError(TAKEN_MESSAGE)
        locked.phone = phone
        locked.is_phone_verified = False
        try:
            with transaction.atomic():
                locked.save(update_fields=["phone", "is_phone_verified", "updated_at"])
        except IntegrityError:
            raise ValidationError(TAKEN_MESSAGE) from None
        audit(
            CHANGE_ACTION,
            entity_type="User",
            entity_id=locked.pk,
            actor=actor,
            old=mask_phone(old),
            new=mask_phone(phone),
            reason=reason[:300],
            ip=ip or "",
        )
    user.phone = phone
    user.is_phone_verified = False
    return _pending_invite_warnings(old)
