"""Suppression definitive d'un produit du catalogue : memes regles partout
(Publication rapide et fiche du produit)."""

from __future__ import annotations

from django.db import router, transaction
from django.db.models.deletion import Collector, ProtectedError

from core.models import audit
from products.models import Product
from products.services import sale_lock

MSG_ORDERED = (
    "Ce produit a déjà des commandes associées et ne peut "
    "pas être supprimé définitivement ; masquez-le à la place."
)


# Mode simple : pas de bouton « masquer », on renvoie a « En vente ».
MSG_NO_DELETE_SIMPLE = (
    "Vente en cours : ce produit ne peut pas être supprimé. "
    "Décoche « En vente » dans Publication rapide pour le retirer."
)
MSG_ORDERED_SIMPLE = (
    "Ce produit a déjà des commandes : il ne peut pas être supprimé. "
    "Décoche « En vente » dans Publication rapide pour le retirer de la vente."
)


class DeletionRefused(Exception):
    pass


def deletion_refusal(product: Product, *, simple: bool = False) -> str | None:
    """Pourquoi la suppression serait refusee, ou None. N'ecrit rien."""
    if sale_lock.ordered_in_live_sale(product):
        return sale_lock.MSG_KEEP
    if sale_lock.in_live_sale(product):
        return MSG_NO_DELETE_SIMPLE if simple else sale_lock.MSG_NO_DELETE
    try:  # memes protections que la suppression (PROTECT)
        Collector(using=router.db_for_write(Product, instance=product)).collect([product])
    except ProtectedError:
        return MSG_ORDERED_SIMPLE if simple else MSG_ORDERED
    return None


def delete_catalog_product(*, product: Product, seller, request, simple: bool = False) -> None:
    """Supprime et journalise, ou leve DeletionRefused avec le message a montrer."""
    refusal = deletion_refusal(product, simple=simple)
    if refusal:
        raise DeletionRefused(refusal)
    product_id = product.pk
    try:
        with transaction.atomic():
            product.delete()
    except ProtectedError as exc:  # commande passee entre-temps
        raise DeletionRefused(MSG_ORDERED_SIMPLE if simple else MSG_ORDERED) from exc
    audit(
        "product.delete",
        entity_type="Product",
        entity_id=product_id,
        actor=request.user,
        request=request,
        is_admin_action=request.user.is_staff,
        acting_for_seller_id=seller.pk,
    )
