"""Photos d'un produit : seul endroit qui ajoute, remplace, classe ou supprime.

Règles : une seule photo principale par produit ; l'ordre est 0, 1, 2… ; le
nombre de photos est limité par le plan de la boutique, à l'ajout uniquement
(rien n'est jamais supprimé après un changement de plan). Chaque écriture
verrouille le produit pour que deux envois simultanés ne se marchent pas dessus.
"""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from core.services.thumbnails import delete_thumbnails
from core.validators import validate_file_field
from products.models import Product, ProductMedia

logger = logging.getLogger(__name__)


def _photos(product):
    return ProductMedia.objects.filter(
        product=product, media_type=ProductMedia.MediaType.IMAGE
    )


def _lock(product) -> None:
    Product.objects.select_for_update().filter(pk=product.pk).values_list("pk").first()


def _forget_prefetch(product) -> None:
    getattr(product, "_prefetched_objects_cache", {}).pop("media", None)


def max_photos_for_seller(seller_id) -> int | None:
    """Limite de photos par produit selon le plan EFFECTIF de la boutique.

    None = pas de limite. En cas d'erreur de lecture on laisse passer (et on
    journalise) : une photo de trop ne coûte rien, un ajout bloqué à tort si.
    """
    if seller_id is None:
        return None
    try:
        from subscriptions.models import Plan, Subscription
        from subscriptions.services.plans import get_max_photos

        with transaction.atomic():
            sub = Subscription.objects.filter(seller_id=seller_id).first()
            plan = Plan.FREE if sub is None or sub.is_expired else sub.plan
            return get_max_photos(plan)
    except Exception:
        logger.exception("Limite de photos illisible, ajout autorisé (boutique %s)", seller_id)
        return None


def max_photos_for(product) -> int | None:
    return max_photos_for_seller(product.owner_id)


def _check_room(product) -> None:
    limit = max_photos_for(product)
    if limit is not None and _photos(product).count() >= limit:
        raise ValidationError(
            f"Maximum {limit} photos par produit avec votre abonnement. "
            "Supprimez une photo ou changez de plan."
        )


@transaction.atomic
def add_product_image(
    *,
    product: Product,
    image_file,
    order: int | None = None,
    role: str = ProductMedia.Role.FREE,
    primary: bool = False,
    alt_text: str = "",
) -> ProductMedia:
    """Ajoute une photo. La première d'un produit devient la principale."""
    if role not in ProductMedia.Role.values:
        raise ValidationError("Vue de photo inconnue.")
    media = ProductMedia(
        product=product,
        media_type=ProductMedia.MediaType.IMAGE,
        file=image_file,
        role=role,
        alt_text=alt_text[:200],
    )
    validate_file_field(media, "file")  # F-02 (pas de full_clean ici)
    _lock(product)
    _check_room(product)

    existing = _photos(product)
    if order is None:
        highest = existing.aggregate(m=Max("order"))["m"]
        order = 0 if highest is None else highest + 1
    media.order = order
    media.is_primary = primary or not existing.exists()
    if media.is_primary:
        existing.filter(is_primary=True).update(is_primary=False)
    media.save()
    _forget_prefetch(product)
    return media


def _remove(media: ProductMedia) -> None:
    """Supprime la ligne, puis ses fichiers une fois la transaction validée."""
    file = media.file
    name = file.name if file else ""
    media.delete()
    if not name or ProductMedia.objects.filter(file=name).exists():
        return

    def drop_files():
        delete_thumbnails(file)
        try:
            file.storage.delete(name)
        except Exception:  # noqa: BLE001 - fichier orphelin, jamais bloquant
            logger.warning("Photo non supprimée du disque : %s", name, exc_info=True)

    transaction.on_commit(drop_files)


@transaction.atomic
def delete_product_image(media: ProductMedia) -> None:
    """Supprime une photo ; si c'était la principale, la suivante prend sa place."""
    product = media.product
    _lock(product)
    was_primary = media.is_primary
    _remove(media)
    if was_primary:
        heir = _photos(product).order_by("order", "id").first()
        if heir:
            heir.is_primary = True
            heir.save(update_fields=["is_primary"])
    _forget_prefetch(product)


@transaction.atomic
def replace_primary_image(*, product: Product, image_file, alt_text: str = "") -> ProductMedia:
    """Remplace la photo principale sans toucher au reste de la galerie.

    Le nouveau fichier est validé AVANT toute suppression (F-02).
    """
    validate_file_field(ProductMedia(product=product), "file", image_file)
    _lock(product)
    _forget_prefetch(product)
    old = Product.objects.get(pk=product.pk).primary_image
    order, role = None, ProductMedia.Role.FREE
    if old:
        order, role = old.order, old.role
        _remove(old)
    return add_product_image(
        product=product,
        image_file=image_file,
        order=order,
        role=role,
        primary=True,
        alt_text=alt_text,
    )


@transaction.atomic
def set_primary_image(media: ProductMedia) -> None:
    _lock(media.product)
    _photos(media.product).filter(is_primary=True).update(is_primary=False)
    media.is_primary = True
    media.save(update_fields=["is_primary"])  # save() : invalide le cache public
    _forget_prefetch(media.product)


def set_image_role(media: ProductMedia, role: str) -> None:
    if role not in ProductMedia.Role.values:
        raise ValidationError("Vue de photo inconnue.")
    media.role = role
    media.save(update_fields=["role"])


@transaction.atomic
def reorder_images(product: Product, media_ids: list[int]) -> None:
    """`media_ids` : toutes les photos du produit, dans le nouvel ordre."""
    _lock(product)
    photos = {m.pk: m for m in _photos(product)}
    if len(media_ids) != len(photos) or set(media_ids) != set(photos):
        raise ValidationError("La liste des photos a changé : rechargez la page.")
    for position, pk in enumerate(media_ids):
        photos[pk].order = position
        photos[pk].save(update_fields=["order"])  # save() : invalide le cache public
    _forget_prefetch(product)
