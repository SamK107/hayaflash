"""Attributs d'une photo produit adaptee aux petits ecrans (WebP, srcset)."""

from __future__ import annotations

from django import template
from django.utils.html import format_html

from core.services.thumbnails import THUMB_SIZES, get_thumbnail

register = template.Library()


@register.simple_tag
def photo_attrs(media, sizes="100vw"):
    """``src srcset sizes width height data-full data-large data-thumb`` d'un ProductMedia.

    Les miniatures sont creees au premier besoin. Si aucune ne peut l'etre,
    on sert l'original : une photo lourde vaut mieux qu'une photo absente.
    ``data-thumb`` / ``data-large`` : miniature et grande image de la visionneuse ;
    ``data-full`` : l'original, pour le zoom.
    """
    if not media or not media.file:
        return ""
    original = media.file.url
    thumbs = {}
    for size in THUMB_SIZES:
        info = get_thumbnail(media.file, size)
        if info:
            thumbs.setdefault(info["width"], info)  # petite photo : tailles identiques
    if not thumbs:
        return format_html('src="{}" data-full="{}"', original, original)
    ordered = [thumbs[w] for w in sorted(thumbs)]
    default = ordered[min(1, len(ordered) - 1)]
    srcset = ", ".join(f"{t['url']} {t['width']}w" for t in ordered)
    return format_html(
        'src="{}" srcset="{}" sizes="{}" width="{}" height="{}" data-full="{}" data-large="{}" data-thumb="{}"',
        default["url"], srcset, sizes, default["width"], default["height"], original,
        ordered[-1]["url"], ordered[0]["url"],
    )
