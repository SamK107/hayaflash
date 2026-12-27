"""La description automatique suit les produits (spec lot B § 3.3) et une
accroche devenue fausse est remplacee (spec lot F § 8).

Tout part apres la validation de la transaction et n'echoue jamais cote
appelant. Sans HAYAFLASH_ASSISTED_SALE (et HAYAFLASH_HEADLINES pour les
accroches), rien n'est programme.
"""

from __future__ import annotations

import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from flash_sales.models import FlashSale
from flash_sales.services.description import (
    REFRESHABLE_STATUSES,
    assisted_sale_enabled,
    refresh_auto_description_safely,
)
from flash_sales.services.headlines import headlines_enabled, replace_false_headline_safely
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


# -- accroches (spec lot F) ----------------------------------------------------

# Champs d'une vente et d'un produit qui peuvent rendre une accroche fausse.
SALE_HEADLINE_FIELDS = {"start_time", "end_time", "category"}
PRODUCT_HEADLINE_FIELDS = {"price", "is_active", "characteristics"}


class _HeadlineCheck:
    """Controle en attente d'une vente : un seul par vente et par transaction."""

    def __init__(self, sale_id: int):
        self.sale_id, self.done = sale_id, False

    def __call__(self):
        self.done = True
        replace_false_headline_safely(self.sale_id)


def _check_headline_later(sale_id: int) -> None:
    # Lu dans la file de la transaction : un point de sauvegarde annule en retire
    # aussi le controle.
    for entry in transaction.get_connection().run_on_commit:
        check = entry[1]
        if isinstance(check, _HeadlineCheck) and check.sale_id == sale_id and not check.done:
            return
    transaction.on_commit(_HeadlineCheck(sale_id), robust=True)


def _check_headlines_of_product(product_id: int) -> None:
    try:
        with transaction.atomic():
            sale_ids = list(
                FlashSaleProduct.objects.filter(
                    product_id=product_id,
                    flash_sale__status__in=REFRESHABLE_STATUSES,
                    flash_sale__end_time__gt=timezone.now(),
                ).values_list("flash_sale_id", flat=True)
            )
    except Exception:
        logger.exception("Ventes du produit %s introuvables pour l'accroche", product_id)
        return
    for sale_id in sale_ids:
        _check_headline_later(sale_id)


@receiver(post_save, sender=FlashSale, dispatch_uid="flash_sales_headline_sale_saved")
def sale_changed_headline(sender, instance, created, update_fields=None, **kwargs):
    if created or not headlines_enabled():
        return  # a la creation, l'ecran ne propose que des accroches vraies
    if update_fields is not None and not SALE_HEADLINE_FIELDS & set(update_fields):
        return
    _check_headline_later(instance.pk)


@receiver(post_save, sender=FlashSaleProduct, dispatch_uid="flash_sales_headline_link_saved")
@receiver(post_delete, sender=FlashSaleProduct, dispatch_uid="flash_sales_headline_link_deleted")
def link_changed_headline(sender, instance, **kwargs):
    if headlines_enabled():
        _check_headline_later(instance.flash_sale_id)


@receiver(post_save, sender=Product, dispatch_uid="flash_sales_headline_product_saved")
def product_changed_headline(sender, instance, created, update_fields=None, **kwargs):
    if created or not headlines_enabled():
        return
    if update_fields is not None and not PRODUCT_HEADLINE_FIELDS & set(update_fields):
        return
    _check_headlines_of_product(instance.pk)
