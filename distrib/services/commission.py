"""Commission HayaFlash (spec §5.5, §15.7).

Calculee au passage a `paid_confirmed` (toute source), des le premier mois :
`clamp(vente × taux, minimum, maximum)` arrondi au FCFA. Elle n'est FACTURABLE
qu'apres `pilot_until` (periode d'essai) : l'encours ne compte que les lignes facturables.

Lot A (`DISTRIB_COMMISSION_V2_ENABLED`) : une boutique maison ne doit rien ; sous
`commission_small_threshold`, le minimum est `commission_min_small`.

Le plafond `commission_max` (1 500 FCFA par defaut) s'applique par ligne de suivi, c'est-a-dire
par article importe : l'interface cliente ne commande qu'un produit a la fois, une commande
porte donc une seule ligne. Une commande API multi-produits aurait un plafond par article.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

from distrib.models import DistribSettlement, Distributor

ZERO = Decimal("0")


def is_house_line(line: DistribSettlement) -> bool:
    """La boutique qui vend l'article est une boutique maison HayaFlash (drapeau du moment).

    On lit le proprietaire du produit importe, jamais `invite.seller` (vide apres reinvitation)."""
    owner = line.imported_product.product.owner  # nullable (produit orphelin)
    return owner is not None and owner.is_house_shop


def scale_amount(distributor: Distributor, sale: Decimal, *, small_rule: bool) -> Decimal:
    """Taux borne par le minimum et le maximum ; `small_rule` : petit minimum sous le seuil."""
    minimum = distributor.commission_min
    if small_rule and sale < distributor.commission_small_threshold:
        minimum = distributor.commission_min_small
    raw = (sale * distributor.commission_rate / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return min(max(raw, minimum), distributor.commission_max)


def commission_for(
    distributor: Distributor, sale_amount, on_date: date, *, house_shop: bool = False
) -> tuple[Decimal, bool]:
    """`(montant en FCFA entiers, facturable ?)` pour une vente confirmee a `on_date`."""
    sale = Decimal(sale_amount)
    new_rules = settings.DISTRIB_COMMISSION_V2_ENABLED
    if sale <= 0 or (new_rules and house_shop):
        return ZERO, False
    amount = scale_amount(distributor, sale, small_rule=new_rules)
    billable = distributor.pilot_until is None or on_date > distributor.pilot_until
    return amount, billable
