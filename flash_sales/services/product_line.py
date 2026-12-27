"""Ligne de produits sous l'accroche (spec lot F § 5) : « Robes · Sacs · … ».

Calculee a l'affichage a partir des produits actifs de la vente, avec le type
d'article du lot E (``Product.characteristics["type"]``). Seuls les types connus
(liste de depart, anciens types, admin) y entrent.
"""

from __future__ import annotations

import logging

from django.db import DatabaseError, transaction

from flash_sales.services.headlines import headlines_enabled
from products import catalog_defaults
from products.models import FlashSaleProduct, ProductType

logger = logging.getLogger(__name__)

MAX_WORDS = 5

# Type d'article (code enregistre) -> mot affiche : liste de depart et anciens types.
PLURALS = {
    **{t[0]: t[1] for family in catalog_defaults.FAMILIES for t in family[5]},
    **catalog_defaults.LEGACY_PLURALS,
}


def plural_map() -> dict[str, str]:
    """``PLURALS`` complete par la base (noms et pluriels regles dans l'admin).
    Types desactives compris : leurs produits existent toujours."""
    words = dict(PLURALS)
    try:
        with transaction.atomic():
            rows = ProductType.objects.values_list("code", "name", "plural")
            words.update({code: plural or name for code, name, plural in rows})
    except DatabaseError:
        logger.exception("Types d'article illisibles")
    return words


def format_line(types, plurals=PLURALS) -> str:
    """Sans doublon, dans l'ordre recu, cinq au plus puis « … »."""
    words = list(dict.fromkeys(plurals[t] for t in types if isinstance(t, str) and t in plurals))
    return " · ".join(words[:MAX_WORDS]) + ("…" if len(words) > MAX_WORDS else "")


def product_lines(sale_ids) -> dict[int, str]:
    """{vente: ligne} en deux requetes (produits, puis noms des types), quel que
    soit le nombre de ventes ; les ventes sans ligne sont absentes.
    Lecture impossible : aucune ligne, la page s'affiche quand meme."""
    types: dict[int, list] = {}
    try:
        rows = (
            FlashSaleProduct.objects.filter(
                flash_sale_id__in=list(sale_ids), is_active=True, product__is_active=True
            )
            .order_by("display_order", "-created_at")
            .values_list("flash_sale_id", "product__characteristics")
        )
        for sale_id, characteristics in rows:
            types.setdefault(sale_id, []).append((characteristics or {}).get("type"))
    except DatabaseError:
        logger.exception("Lignes de produits illisibles")
        return {}
    if not any(value for values in types.values() for value in values):
        return {}
    plurals = plural_map()
    lines = {sale_id: format_line(values, plurals) for sale_id, values in types.items()}
    return {sale_id: line for sale_id, line in lines.items() if line}


def product_line(sale_id: int) -> str:
    """Ligne d'une vente ; vide si les accroches sont coupees."""
    if not headlines_enabled():
        return ""
    return product_lines([sale_id]).get(sale_id, "")


def attach_product_lines(sales) -> None:
    """Pose ``product_line`` sur une liste de ventes (instances ou dictionnaires
    du Marche). Rien si les accroches sont coupees."""
    if not headlines_enabled() or not sales:
        return
    lines = product_lines(s["id"] if isinstance(s, dict) else s.pk for s in sales)
    for sale in sales:
        if isinstance(sale, dict):
            sale["product_line"] = lines.get(sale["id"], "")
        else:
            sale.product_line = lines.get(sale.pk, "")
