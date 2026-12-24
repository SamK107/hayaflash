"""Ce qu'un vendeur peut encore modifier selon l'etat de la vente (F-192). Seule source de la regle.

- vente a venir : libre ;
- vente en cours : on peut ajouter des produits (usage du live) ; les prix deja en vente
  sont figes, le stock peut seulement augmenter, un produit deja commande ne peut pas etre
  retire ; un produit sans commande peut etre masque, pas supprime ;
- vente terminee, annulee ou en execution : lecture seule.

La regle vaut pour toutes les entrees (vendeur, API, saisie assistee de l'equipe).
Le catalogue est partage entre les ventes : un produit present dans une vente en cours
garde les memes protections quand on passe par une autre vente.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

from flash_sales.models import FlashSale
from flash_sales.services.ordering import (
    SELLER_STATE_LIVE,
    SELLER_STATE_UPCOMING,
    live_now_q,
    seller_sale_state,
)
from orders.models import OrderItem, OrderStatus

OPEN = "open"
LIVE = "live"
LOCKED = "locked"

MSG_LOCKED = (
    "Cette vente est terminée : elle est en lecture seule. "
    "Duplique-la dans une nouvelle vente pour la modifier."
)
MSG_PRICE = "Vente en cours : le prix ne peut pas être modifié."
MSG_STOCK = "Vente en cours : le stock peut seulement augmenter."
MSG_KEEP = "Vente en cours : ce produit a déjà été commandé, il ne peut pas être retiré."
MSG_NO_DELETE = "Vente en cours : ce produit ne peut pas être supprimé. Masque-le plutôt."


def edit_mode(sale: FlashSale) -> str:
    state = seller_sale_state(sale)
    if state == SELLER_STATE_UPCOMING:
        return OPEN
    if state == SELLER_STATE_LIVE:
        return LIVE
    return LOCKED


def can_add_products(sale: FlashSale) -> bool:
    return edit_mode(sale) != LOCKED


def assert_can_add_products(sale: FlashSale) -> None:
    if not can_add_products(sale):
        raise ValidationError(MSG_LOCKED)


def _live_sales_of(product):
    return FlashSale.objects.filter(live_now_q(), flash_sale_products__product=product)


def in_live_sale(product) -> bool:
    return _live_sales_of(product).exists()


def ordered_in_live_sale(product) -> bool:
    """Une commande non annulee porte sur ce produit dans une vente en cours."""
    return (
        OrderItem.objects.filter(product=product, order__flash_sale__in=_live_sales_of(product))
        .exclude(order__status=OrderStatus.CANCELLED)
        .exists()
    )
