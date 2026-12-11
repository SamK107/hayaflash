"""« Appliquer au produit » : ajoute l'image traitee aux photos du produit (SPEC_09 §2).

Ne supprime aucune photo ; passe par le service multi-images `add_product_image`
(validation, limite du plan, redimensionnement). La vue (face, dos, detail, porte, libre)
vient du nom du fichier d'origine ; « photo principale » utilise `primary=True` du service
(l'ancienne principale reste dans la galerie). Hors `orders/` et `payments/`.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

from products.models import Product, ProductMedia
from products.services.images import add_product_image

from ..models import StudioCreation
from .naming import view_from_filename


def shop_products(shop):
    return Product.objects.filter(owner=shop, is_active=True).order_by("name")


@transaction.atomic
def apply_to_product(creation: StudioCreation, product: Product, *, primary: bool = False) -> ProductMedia:
    if product.owner_id != creation.shop_id:
        raise ValidationError("Ce produit n'est pas dans ta boutique.")
    if creation.applied_media_id:
        raise ValidationError("Cette image est déjà ajoutée à un produit.")
    with creation.image.open("rb") as fh:
        data = fh.read()
    media = add_product_image(
        product=product,
        image_file=ContentFile(data, name="studio.webp"),
        role=view_from_filename(creation.asset.original_name),
        primary=primary,
    )
    creation.product = product
    creation.applied_media = media
    creation.review = StudioCreation.Review.KEPT
    creation.save(update_fields=["product", "applied_media", "review"])
    return media
