"""Numero qui recoit les paiements des clientes (SPEC_06 F3.2). Seule source de la regle."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

DISTRIBUTOR = "distributor"
PAYMENT_PHONE = "payment_phone"
LOGIN = "login"


@dataclass(frozen=True)
class PaymentNumber:
    phone: str  # "" : aucun numero a afficher
    source: str  # DISTRIBUTOR, PAYMENT_PHONE, LOGIN ou ""


NONE = PaymentNumber("", "")


def payment_number_for(seller, product_ids: Iterable[int] = ()) -> PaymentNumber:
    """1. produit d'un grossiste : son numero Orange Money, jamais de repli sur la revendeuse ;
    2. sinon ``payment_phone`` ; 3. sinon le numero de connexion (jamais pour une boutique maison).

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
    if seller.is_house_shop:
        return NONE
    return PaymentNumber(seller.user.phone or "", LOGIN)
