"""Balises HayaStudio utilisables hors de l'app (liens d'entree du tableau de bord et du menu)."""

from __future__ import annotations

from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def studio_enabled() -> bool:
    return bool(getattr(settings, "STUDIO_ENABLED", False))
