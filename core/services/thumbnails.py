"""Miniatures WebP generees a la demande pour les pages publiques legeres (Marche).

Les photos produits sont stockees a 1600 px max (``image_optimize``) : trop
lourdes pour une vitrine sur 3G. Une miniature (200 px vignettes, 480 px image
principale) est creee au premier besoin a cote de l'original
(``<dossier>/thumbs/<taille>/<nom>.webp``) puis reutilisee : aucune migration,
aucun champ de modele. Les dimensions sont mises en cache (1 jour) pour ne pas
rouvrir le fichier a chaque calcul du snapshot.

Best-effort : en cas d'echec (fichier absent, format illisible) on renvoie None
et l'appelant affiche un bloc de couleur ; l'original n'est jamais servi.
"""

from __future__ import annotations

import io
import logging
import posixpath

from django.core.cache import cache
from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

THUMB_SMALL = 200
THUMB_MAIN = 480
THUMB_LARGE = 960  # plein ecran de telephone (srcset)
THUMB_SIZES = (THUMB_SMALL, THUMB_MAIN, THUMB_LARGE)
WEBP_QUALITY = 78
# Apercu d'un lien partage (og:image) : JPEG, lu par WhatsApp seulement s'il est leger.
SHARE_SIZE = 1200
SHARE_MAX_BYTES = 300_000
SHARE_QUALITIES = (80, 65, 50)
_OK_TTL = 86400
_FAIL_TTL = 300


def thumbnail_name(name: str, size: int) -> str:
    directory, base = posixpath.split(name.replace("\\", "/"))
    stem = posixpath.splitext(base)[0]
    return posixpath.join(directory, "thumbs", str(size), f"{stem}.webp")


def _cache_key(name: str, size: int) -> str:
    return f"hf:thumb:{size}:{name}"


def _generate(field_file, target: str, size: int) -> dict:
    from PIL import Image, ImageOps

    storage = field_file.storage
    if not storage.exists(target):
        with storage.open(field_file.name, "rb") as fh:
            img = Image.open(fh)
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            img.thumbnail((size, size), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=WEBP_QUALITY, method=4)
        storage.save(target, ContentFile(buf.getvalue()))
    with storage.open(target, "rb") as fh:
        width, height = Image.open(fh).size
    return {"url": storage.url(target), "width": width, "height": height}


def get_thumbnail(field_file, size: int) -> dict | None:
    """``{"url", "width", "height"}`` de la miniature WebP, ou None."""
    if not field_file or not field_file.name:
        return None
    key = _cache_key(field_file.name, size)
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    try:
        info = _generate(field_file, thumbnail_name(field_file.name, size), size)
    except Exception:  # noqa: BLE001 - best-effort, jamais bloquant
        logger.warning("thumbnail failed name=%s size=%s", field_file.name, size, exc_info=True)
        cache.set(key, {}, _FAIL_TTL)
        return None
    cache.set(key, info, _OK_TTL)
    return info


def share_name(name: str) -> str:
    directory, base = posixpath.split(name.replace("\\", "/"))
    return posixpath.join(directory, "thumbs", "share", f"{posixpath.splitext(base)[0]}.jpg")


def _generate_share(field_file, target: str) -> None:
    from PIL import Image, ImageOps

    with field_file.storage.open(field_file.name, "rb") as fh:
        img = ImageOps.exif_transpose(Image.open(fh)).convert("RGBA")
    img.thumbnail((SHARE_SIZE, SHARE_SIZE), Image.LANCZOS)
    flat = Image.new("RGB", img.size, "white")  # le JPEG n'a pas de transparence
    flat.paste(img, mask=img.getchannel("A"))
    for quality in SHARE_QUALITIES:
        buf = io.BytesIO()
        flat.save(buf, "JPEG", quality=quality, optimize=True)
        if buf.tell() <= SHARE_MAX_BYTES:
            break
    field_file.storage.save(target, ContentFile(buf.getvalue()))


def get_share_image_url(field_file) -> str | None:
    """URL d'une copie JPEG legere pour l'apercu d'un lien, ou None."""
    if not field_file or not field_file.name:
        return None
    target = share_name(field_file.name)
    try:
        if not field_file.storage.exists(target):
            _generate_share(field_file, target)
        return field_file.storage.url(target)
    except Exception:  # noqa: BLE001 - best-effort, jamais bloquant
        logger.warning("share image failed name=%s", field_file.name, exc_info=True)
        return None


def delete_thumbnails(field_file) -> None:
    """Supprime les miniatures d'un fichier (avant la suppression de l'original)."""
    if not field_file or not field_file.name:
        return
    for size in THUMB_SIZES:
        try:
            field_file.storage.delete(thumbnail_name(field_file.name, size))
        except Exception:  # noqa: BLE001
            logger.warning("thumbnail delete failed name=%s", field_file.name, exc_info=True)
        cache.delete(_cache_key(field_file.name, size))
    try:
        field_file.storage.delete(share_name(field_file.name))
    except Exception:  # noqa: BLE001
        logger.warning("thumbnail delete failed name=%s", field_file.name, exc_info=True)
