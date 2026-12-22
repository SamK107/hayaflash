from __future__ import annotations

import re

from django import template

register = template.Library()


@register.filter
def thousands(value) -> str:
    """Format a number with a space as thousands separator (e.g. 40000 -> '40 000')."""
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return value
    return f"{n:,}".replace(",", " ")


@register.filter
def compact_lines(value) -> str:
    """Supprime les lignes vides d'un texte (sauts de ligne conserves), pour un repli propre."""
    text = (value or "").replace("\r\n", "\n")
    return re.sub(r"\n\s*\n+", "\n", text).strip()


@register.filter
def initial(name) -> str:
    """Initiale d'un nom pour la pastille de compte ; vide si ce n'est pas une lettre."""
    first = str(name or "").strip()[:1]
    return first.upper() if first.isalpha() else ""
