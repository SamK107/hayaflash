"""Boutiques maison (SPEC_06 F2) : boutiques creees par l'equipe HayaFlash pour le pilote.

Numeros fictifs (F2.3, D5) : plage reservee ``+223 01 00 00 00`` a ``+223 01 00 99 99``.
Un numero national malien compte 8 chiffres et ne commence jamais par 0 : ces numeros ne
joignent personne, tout en passant la validation existante (``core.countries`` verifie
l'indicatif et la longueur, ``accounts.models.phone_validator`` le format international).
La plage commence par « 01 » et non par « 00 » : le formulaire d'invitation du grossiste
refuse une saisie qui commence par 00 (``distrib.services.phones.build_e164``).
Pour se connecter, saisir le numero complet avec « +223 ».

R-M1 : rien n'est jamais envoye vers un numero de boutique maison (SMS, WhatsApp,
notification, lien « wa.me » de l'equipe).
"""

from __future__ import annotations

import logging
import re

from django.conf import settings

logger = logging.getLogger(__name__)

# Regle 9 (28/12/2026) : affiche aux clientes a la place de tout numero de paiement.
HOUSE_PAYMENT_TEXT = (
    "Paiement à la livraison : espèces ou mobile money, après avoir vu l'article."
)

# 29/12/2026 : qui vend, qui livre (page de vente et confirmation).
HOUSE_SELLER_TEXT = "Vendu par HayaFlash, livré et encaissé par notre partenaire."


def team_whatsapp_url() -> str:
    """Lien WhatsApp de l'equipe (HAYAFLASH_TEAM_WHATSAPP) ; "" si non renseigne.

    8 chiffres sans indicatif = numero malien (``canonical_phone``).
    """
    digits = canonical_phone(getattr(settings, "HAYAFLASH_TEAM_WHATSAPP", "")).lstrip("+")
    return f"https://wa.me/{digits}" if len(digits) >= 8 else ""


HOUSE_PHONE_PREFIX = "+2230100"
HOUSE_PHONE_LENGTH = len(HOUSE_PHONE_PREFIX) + 4


def canonical_phone(phone: str | None) -> str:
    """``+<indicatif><numero>`` a partir des ecritures courantes ; "" si vide.

    Un numero de 8 chiffres sans indicatif est lu comme un numero malien.
    """
    cleaned = re.sub(r"[^\d+]", "", phone or "")
    digits = cleaned.lstrip("+")
    if not digits:
        return ""
    if not cleaned.startswith("+"):
        if digits.startswith("00") and len(digits) > 10:
            digits = digits[2:]
        elif len(digits) == 8:
            digits = f"223{digits}"
    return f"+{digits}"


def is_reserved_house_phone(phone: str | None) -> bool:
    number = canonical_phone(phone)
    return len(number) == HOUSE_PHONE_LENGTH and number.startswith(HOUSE_PHONE_PREFIX)


def is_house_destination(phone: str | None) -> bool:
    """Vrai si aucun envoi ne doit partir vers ce numero (R-M1).

    La plage reservee est refusee sans lecture de base. Les autres numeros d'une boutique
    maison (connexion ou paiement) sont lus en base ; si cette lecture echoue, seule la
    plage reservee protege (journalise).
    """
    number = canonical_phone(phone)
    if not number:
        return False
    if is_reserved_house_phone(number):
        return True
    from django.db.models import Q

    from accounts.models import SellerProfile

    spellings = [number, number[1:]]
    try:
        return SellerProfile.objects.filter(
            Q(user__phone__in=spellings) | Q(payment_phone__in=spellings), is_house_shop=True
        ).exists()
    except Exception as exc:
        logger.warning("Controle boutique maison impossible : %s", type(exc).__name__)
        return False
