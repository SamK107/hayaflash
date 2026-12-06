"""Numero qui recoit les paiements des clientes (SPEC_06 F3.2). Seule source de la regle."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

DISTRIBUTOR = "distributor"
PAYMENT_PHONE = "payment_phone"


@dataclass(frozen=True)
class PaymentNumber:
    phone: str  # "" : aucun numero a afficher
    source: str  # DISTRIBUTOR, PAYMENT_PHONE ou ""


NONE = PaymentNumber("", "")


def payment_number_for(seller, product_ids: Iterable[int] = ()) -> PaymentNumber:
    """1. produit d'un grossiste : son numero Orange Money, jamais de repli sur la revendeuse ;
    2. sinon ``payment_phone`` ; 3. sinon aucun numero (jamais le numero de connexion).

    Une commande qui melange un produit du grossiste avec un autre produit n'a pas de numero
    unique : on n'en affiche aucun plutot qu'un mauvais.
    """
    ids = set(product_ids)
    if ids:
        from distrib.models import ImportedProduct

        rows = list(
            ImportedProduct.objects.filter(product_id__in=ids).values_list(
                "product_id",
                "wholesale_product__distributor_id",
                "wholesale_product__distributor__orange_money_number",
            )
        )
        if rows:
            if {r[0] for r in rows} == ids and len({r[1] for r in rows}) == 1:
                return PaymentNumber(rows[0][2] or "", DISTRIBUTOR)
            return NONE
    if seller.payment_phone:
        return PaymentNumber(seller.payment_phone, PAYMENT_PHONE)
    # Decision du 06/12 (ecart assume avec SPEC_06 F3.2 regle 3) : le numero de connexion
    # n'est jamais montre ni enregistre sur la commande.
    return NONE


# ── Modification (SPEC_06 F3.3) ──────────────────────────────────────────────

CHANGE_ACTION = "shop.payment_phone_changed"


def mask_phone(phone: str | None) -> str:
    """Numero partiellement masque pour le journal d'audit : ``+223******33``."""
    value = phone or ""
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:4]}{'*' * (len(value) - 6)}{value[-2:]}"


def record_payment_phone_change(seller, old: str, *, actor, request=None) -> None:
    """Date la modification et la trace (numeros masques)."""
    from django.utils import timezone

    from core.models import audit

    seller.payment_phone_changed_at = timezone.now()
    seller.save(update_fields=["payment_phone", "payment_phone_changed_at", "updated_at"])
    audit(
        CHANGE_ACTION,
        entity_type="SellerProfile",
        entity_id=seller.pk,
        actor=actor,
        request=request,
        old=mask_phone(old),
        new=mask_phone(seller.payment_phone),
    )


def set_payment_phone(seller, phone: str, *, actor, request=None) -> bool:
    """Enregistre le numero (``""`` = retrait). False si rien ne change.

    La saisie est deja validee et normalisee par l'appelant ; les commandes passees
    gardent leur numero fige.
    """
    from django.db import transaction

    old = seller.payment_phone
    if phone == old:
        return False
    with transaction.atomic():
        seller.payment_phone = phone
        record_payment_phone_change(seller, old, actor=actor, request=request)
    return True
