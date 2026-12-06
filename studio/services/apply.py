"""« Appliquer au produit » : ajoute l'image traitee aux photos du produit (SPEC_09 §2).

Ne supprime ni ne modifie aucune photo existante ; passe par le service existant
`add_product_image` (validation + redimensionnement). Hors `orders/` et `payments/`.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max, Min

from products.models import Product, ProductMedia
from products.services.crud import add_product_image

from ..models import StudioCreation


def shop_products(shop):
    return Product.objects.filter(owner=shop, is_active=True).order_by("name")


@transaction.atomic
def apply_to_product(creation: StudioCreation, product: Product, *, primary: bool = False) -> ProductMedia:
    if product.owner_id != creation.shop_id:
        raise ValidationError("Ce produit n'est pas dans ta boutique.")
    if creation.applied_media_id:
        raise ValidationError("Cette image est déjà ajoutée à un produit.")
    existing = ProductMedia.objects.filter(product=product, media_type=ProductMedia.MediaType.IMAGE)
    bounds = existing.aggregate(lo=Min("order"), hi=Max("order"))
    if bounds["lo"] is None:
        order = 0
    else:
        order = bounds["lo"] - 1 if primary else bounds["hi"] + 1
    with creation.image.open("rb") as fh:
        data = fh.read()
    media = add_product_image(product=product, image_file=ContentFile(data, name="studio.webp"), order=order)
    creation.product = product
    creation.applied_media = media
    creation.review = StudioCreation.Review.KEPT
    creation.save(update_fields=["product", "applied_media", "review"])
    return media
