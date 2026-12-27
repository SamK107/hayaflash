"""Suppression definitive d'un produit du catalogue : memes regles partout
(Publication rapide et fiche du produit)."""

from __future__ import annotations

from django.db import transaction
from django.db.models.deletion import ProtectedError

from core.models import audit
from products.models import Product
from products.services import sale_lock

MSG_ORDERED = (
    "Ce produit a déjà des commandes associées et ne peut "
    "pas être supprimé définitivement ; masquez-le à la place."
)


class DeletionRefused(Exception):
    pass


def delete_catalog_product(*, product: Product, seller, request) -> None:
    """Supprime et journalise, ou leve DeletionRefused avec le message a montrer."""
    if sale_lock.ordered_in_live_sale(product):
        raise DeletionRefused(sale_lock.MSG_KEEP)
    if sale_lock.in_live_sale(product):
        raise DeletionRefused(sale_lock.MSG_NO_DELETE)
    product_id = product.pk
    try:
        with transaction.atomic():
            product.delete()
    except ProtectedError as exc:  # commandes existantes (PROTECT)
        raise DeletionRefused(MSG_ORDERED) from exc
    audit(
        "product.delete",
        entity_type="Product",
        entity_id=product_id,
        actor=request.user,
        request=request,
        is_admin_action=request.user.is_staff,
        acting_for_seller_id=seller.pk,
    )
