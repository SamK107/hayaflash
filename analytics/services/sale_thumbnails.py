"""Vignettes des produits d'une vente sur la page boutique /s/ (lot E, 27/12).

Photos seulement, jamais de prix. Une seule requete pour toutes les ventes.
"""

from __future__ import annotations

from core.services.thumbnails import THUMB_SMALL, get_thumbnail
from products.models import ProductMedia

MAX_THUMBS = 5


def attach_thumbnails(sales) -> None:
    """Pose ``thumbs`` ([{url, name}]) sur chaque vente : miniature de la premiere
    photo des produits actifs, dans l'ordre de la vente. Jamais l'original : une
    photo illisible est ignoree."""
    for sale in sales:
        sale.thumbs = []
    if not sales:
        return
    by_id = {sale.pk: sale for sale in sales}
    # Un seul filter() : les conditions portent sur le meme lien vente-produit.
    rows = (
        ProductMedia.objects.filter(
            product__flash_sale_links__flash_sale_id__in=list(by_id),
            product__flash_sale_links__is_active=True,
            product__is_active=True,
            media_type=ProductMedia.MediaType.IMAGE,
        )
        .exclude(file="")
        .exclude(file=None)
        .order_by(
            "product__flash_sale_links__display_order",
            "-product__flash_sale_links__created_at",
            "product_id",
            "-is_primary",
            "order",
            "pk",
        )
        .values_list("product__flash_sale_links__flash_sale_id", "product_id", "product__name", "file")
    )
    seen: set[tuple[int, int]] = set()
    for sale_id, product_id, name, file in rows:
        thumbs = by_id[sale_id].thumbs
        if (sale_id, product_id) in seen or len(thumbs) >= MAX_THUMBS:
            continue
        seen.add((sale_id, product_id))
        info = get_thumbnail(ProductMedia(file=file).file, THUMB_SMALL)
        if info:
            thumbs.append({"url": info["url"], "name": name})
