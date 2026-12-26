"""La description automatique suit les produits (spec lot B § 3.3).

Le recalcul part apres la validation de la transaction et n'echoue jamais cote
appelant. Sans HAYAFLASH_ASSISTED_SALE, rien n'est programme.
"""

from __future__ import annotations

import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from flash_sales.services.description import (
    assisted_sale_enabled,
    refresh_auto_description_safely,
)
from products.models import FlashSaleProduct, Product

logger = logging.getLogger(__name__)

# Champs d'un produit qui changent le texte (pas le stock).
PRODUCT_FIELDS = {"price", "is_active"}


def _refresh_sales_of_product(product_id: int) -> None:
    try:
        sale_ids = list(
            FlashSaleProduct.objects.filter(
                product_id=product_id, flash_sale__description_auto=True
            ).values_list("flash_sale_id", flat=True)
        )
    except Exception:
        logger.exception("Ventes du produit %s introuvables pour la description", product_id)
        return
    for sale_id in sale_ids:
        refresh_auto_description_safely(sale_id)


@receiver(post_save, sender=FlashSaleProduct, dispatch_uid="flash_sales_desc_link_saved")
@receiver(post_delete, sender=FlashSaleProduct, dispatch_uid="flash_sales_desc_link_deleted")
def link_changed(sender, instance, **kwargs):
    if not assisted_sale_enabled():
        return
    sale_id = instance.flash_sale_id
    transaction.on_commit(lambda: refresh_auto_description_safely(sale_id), robust=True)


@receiver(post_save, sender=Product, dispatch_uid="flash_sales_desc_product_saved")
def product_changed(sender, instance, created, update_fields=None, **kwargs):
    if created or not assisted_sale_enabled():
        return  # un produit neuf n'est encore dans aucune vente
    if update_fields is not None and not PRODUCT_FIELDS & set(update_fields):
        return
    product_id = instance.pk
    transaction.on_commit(lambda: _refresh_sales_of_product(product_id), robust=True)
