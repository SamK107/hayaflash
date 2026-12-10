"""Nom des fichiers telecharges : ``nom-du-produit__vue``, puis ``-2``, ``-3`` en cas de doublon.

Meme convention que ``products/services/photo_matching.py`` (branche task/multi-images), qui LIT
ces noms. A la fusion des deux branches : une seule fonction commune pour les produire et les lire.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from django.db.models import Q
from django.utils.text import slugify

from ..models import StudioCreation

SEPARATOR = "__"
VIEWS = ("face", "dos", "detail", "porte")
FREE_VIEW = "libre"


def product_key(name: str) -> str:
    return slugify(name.replace("_", " "))


def view_from_filename(filename: str) -> str:
    """Derniere vue citee dans le nom d'origine (« 06_Sac_Porté (1).png » -> porte), sinon libre."""
    words = slugify(PurePosixPath(filename or "").stem.replace("_", " ")).split("-")
    return next((w for w in reversed(words) if w in VIEWS), FREE_VIEW)


def _base_name(creation: StudioCreation) -> str:
    """``produit__vue``, ou chaine vide sans produit rattache."""
    product = creation.product or creation.asset.product
    key = product_key(product.name) if product else ""
    return f"{key}{SEPARATOR}{view_from_filename(creation.asset.original_name)}" if key else ""


def download_stem(creation: StudioCreation) -> str:
    """Nom sans extension. Les affiches et les photos sans produit gardent ``hayastudio-<id>``."""
    base = _base_name(creation) if creation.kind == StudioCreation.Kind.PHOTO else ""
    if not base:
        return f"hayastudio-{creation.pk}"
    asset = creation.asset
    same_lot = Q(asset__batch=asset.batch) if asset.batch else Q(asset=asset)
    earlier = StudioCreation.objects.filter(
        same_lot, shop=creation.shop_id, kind=StudioCreation.Kind.PHOTO, pk__lt=creation.pk
    ).select_related("product", "asset__product")
    rank = 1 + sum(1 for other in earlier if _base_name(other) == base)
    return f"{base}-{rank}" if rank > 1 else base
