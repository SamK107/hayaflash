"""Ligne de produits sous l'accroche (spec lot F § 5) : « Robes · Sacs · … ».

Calculee a l'affichage a partir des produits actifs de la vente, avec le type
d'article du lot E (``Product.characteristics["type"]``). Seuls les types connus
de products/services/naming.py y entrent.
"""

from __future__ import annotations

import logging

from django.db import DatabaseError

from flash_sales.services.headlines import headlines_enabled
from products.models import FlashSaleProduct

logger = logging.getLogger(__name__)

MAX_WORDS = 5

# Type d'article (naming.TYPES) -> mot affiche.
PLURALS = {
    "Robe": "Robes",
    "Boubou": "Boubous",
    "Chemise": "Chemises",
    "Pantalon": "Pantalons",
    "T-shirt": "T-shirts",
    "Jupe": "Jupes",
    "Sac": "Sacs",
    "Foulard": "Foulards",
    "Chaussures": "Chaussures",
    "Sandales": "Sandales",
    "Baskets": "Baskets",
    "Talons": "Talons",
    "Bottes": "Bottes",
    "Parfum": "Parfums",
    "Crème": "Crèmes",
    "Maquillage": "Maquillage",
    "Savon": "Savons",
    "Huile": "Huiles",
    "Perruque": "Perruques",
    "Mèches": "Mèches",
    "Téléphone": "Téléphones",
    "Écouteurs": "Écouteurs",
    "Chargeur": "Chargeurs",
    "Montre": "Montres",
    "Télévision": "Télévisions",
    "Ventilateur": "Ventilateurs",
    "Riz": "Riz",
    "Sucre": "Sucre",
    "Lait": "Lait",
    "Jus": "Jus",
    "Épices": "Épices",
    "Drap": "Draps",
    "Rideau": "Rideaux",
    "Tapis": "Tapis",
    "Marmite": "Marmites",
    "Vaisselle": "Vaisselle",
    "Lampe": "Lampes",
}


def format_line(types) -> str:
    """Sans doublon, dans l'ordre recu, cinq au plus puis « … »."""
    words = list(dict.fromkeys(PLURALS[t] for t in types if isinstance(t, str) and t in PLURALS))
    return " · ".join(words[:MAX_WORDS]) + ("…" if len(words) > MAX_WORDS else "")


def product_lines(sale_ids) -> dict[int, str]:
    """{vente: ligne} en une seule requete ; les ventes sans ligne sont absentes.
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
    lines = {sale_id: format_line(values) for sale_id, values in types.items()}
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
