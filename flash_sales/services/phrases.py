"""Titres proposes par la vente assistee (spec lot B § 4.1 et § 6.2).

Phrases fixes, choisies selon le type de produits et le moment du debut. Elles
ne promettent rien : ni promo, ni stock, ni nouveaute.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.utils import timezone

MOMENTS = ("matin", "journee", "soir", "autre")
WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

# type -> (groupe avec article, groupe sans article, groupe apres « Notre vente »)
_SUBJECTS = {
    "mode": ("la mode", "Mode", "mode"),
    "chaussures": ("les chaussures", "Chaussures", "chaussures"),
    "beaute": ("la beauté", "Beauté", "beauté"),
    "electronique": ("les appareils", "Appareils", "appareils"),
    "alimentation": ("les provisions", "Provisions", "provisions"),
    "maison": ("la déco maison", "Déco maison", "déco maison"),
    "autre": ("les articles", "Articles", "articles"),
}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def moment_for(start: datetime) -> str:
    """« matin » avant 12 h, « soir » a partir de 17 h, sinon « journee »."""
    hour = timezone.localtime(start).hour
    if hour < 12:
        return "matin"
    return "soir" if hour >= 17 else "journee"


def title_proposals(category: str, moment: str, day: date, *, today: bool = False) -> list[str]:
    """Trois titres ; le premier est celui pre-choisi."""
    the, bare, noun = _SUBJECTS.get(category) or _SUBJECTS["autre"]
    if moment == "autre":
        return [f"{_cap(the)} en vente", f"Notre vente {noun}", f"À vendre : {the}"]

    weekday = WEEKDAYS[day.weekday()]
    part = {"matin": "matin", "soir": "soir", "journee": ""}[moment]
    if today:
        when = f"ce {part}" if part else "aujourd'hui"
        first = f"{_cap(the)} de {when}" if part else f"{_cap(the)} d'{when}"
        second = f"{bare} : vente {when}"
    else:
        when = f"{weekday} {part}".strip()
        first = f"{_cap(the)} de {when}"
        second = f"{bare} : vente de {weekday}"
    return [first, second, f"{_cap(when)} : {the}"]


def _every_proposal(category: str):
    monday = date(2024, 1, 1)
    for moment in MOMENTS:
        for offset in range(7):
            for today in (False, True):
                yield title_proposals(category, moment, monday + timedelta(days=offset), today=today)


def is_proposed_title(title: str, category: str) -> bool:
    """Vrai si le titre est l'une des propositions de ce type, quel que soit le jour."""
    return any(title in titles for titles in _every_proposal(category))


def proposal_index(title: str) -> int | None:
    """Rang du titre parmi les propositions, tous types et tous moments ; None = saisi."""
    for category in _SUBJECTS:
        for titles in _every_proposal(category):
            if title in titles:
                return titles.index(title)
    return None
