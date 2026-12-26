"""Vente sans produit actif (spec lot B § 7.6 et § 7.7 points 3 et 6).

Tant qu'une vente n'a aucun produit actif : ni lien de partage ni QR code, pas
d'ouverture manuelle, pas de liste publique. Sans HAYAFLASH_ASSISTED_SALE, rien
ne change.
"""

from __future__ import annotations

from django.db.models import Exists, OuterRef, Q

from flash_sales.services.description import assisted_sale_enabled
from products.models import FlashSaleProduct


def _active_links():
    return FlashSaleProduct.objects.filter(is_active=True, product__is_active=True)


def is_empty_sale(sale) -> bool:
    """Vrai si la regle s'applique a cette vente : interrupteur et aucun produit actif."""
    return assisted_sale_enabled() and not _active_links().filter(flash_sale=sale).exists()


def listable_sales_q() -> Q:
    """A ajouter a toute liste publique de ventes (FlashSale)."""
    if not assisted_sale_enabled():
        return Q()
    return Q(Exists(_active_links().filter(flash_sale=OuterRef("pk"))))
