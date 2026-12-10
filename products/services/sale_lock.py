"""Ce qu'un vendeur peut encore modifier selon l'etat de la vente (F-192). Seule source de la regle.

- vente a venir : libre ;
- vente en cours : le stock peut seulement augmenter, prix et liste des produits figes ;
- vente terminee, annulee ou en execution : lecture seule.

Le catalogue est partage entre les ventes : un produit present dans une vente en cours
garde son prix et son stock minimum meme quand on passe par une autre vente.
"""

from __future__ import annotations

from flash_sales.models import FlashSale
from flash_sales.services.ordering import (
    SELLER_STATE_LIVE,
    SELLER_STATE_UPCOMING,
    live_now_q,
    seller_sale_state,
)

OPEN = "open"
LIVE = "live"
LOCKED = "locked"

MSG_LOCKED = (
    "Cette vente est terminée : elle est en lecture seule. "
    "Duplique-la dans une nouvelle vente pour la modifier."
)
MSG_NO_ADD = "Vente en cours : tu ne peux pas ajouter de produit. Tu peux seulement augmenter le stock."
MSG_PRICE = "Vente en cours : le prix ne peut pas être modifié."
MSG_STOCK = "Vente en cours : le stock peut seulement augmenter."
MSG_KEEP = "Vente en cours : ce produit ne peut pas être retiré."


def edit_mode(sale: FlashSale) -> str:
    state = seller_sale_state(sale)
    if state == SELLER_STATE_UPCOMING:
        return OPEN
    if state == SELLER_STATE_LIVE:
        return LIVE
    return LOCKED


def in_live_sale(product) -> bool:
    return FlashSale.objects.filter(live_now_q(), flash_sale_products__product=product).exists()
