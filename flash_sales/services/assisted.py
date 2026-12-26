"""Valeurs proposees par la vente assistee (spec lot B § 3.1 et § 6.2)."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.market_windows import (
    hour_label,
    market_windows_enabled,
    next_proposed_starts,
    window_end,
)
from flash_sales.services.phrases import (
    NIGHT_ENDS,
    WEEKDAYS,
    is_today,
    moment_for,
    sale_day,
)

SLOT_VALUE_FORMAT = "%Y-%m-%dT%H:%M"
DEFAULT_DURATION_MINUTES = 60
MIN_DURATION_MINUTES = 15  # minimum de la duree personnalisee du formulaire
ZONE_MAX_LENGTH = 200


def _day_label(start: datetime, now: datetime) -> str:
    """« Ce soir », « Aujourd'hui », « Demain » ou le jour. Avant 5 h, l'heure
    se dit avec le soir de la veille."""
    if is_today(start, now):
        return "Ce soir" if moment_for(start) == "soir" else "Aujourd'hui"
    day = sale_day(start)
    night = " soir" if timezone.localtime(start).hour < NIGHT_ENDS else ""
    if day == timezone.localtime(now).date() + timedelta(days=1):
        return f"Demain{night}"
    return f"{WEEKDAYS[day.weekday()].capitalize()}{night}"


def upcoming_slots(now: datetime) -> list[tuple[str, str, datetime]]:
    """Boutons « Quand ? » : (valeur postee, libelle, debut)."""
    slots = []
    for start in next_proposed_starts(now):
        local = timezone.localtime(start)
        label = f"{_day_label(start, now)} {hour_label(local.time())}"
        slots.append((local.strftime(SLOT_VALUE_FORMAT), label, start))
    return slots


def shortened_minutes(start: datetime) -> int | None:
    """Duree qui remplace l'heure par defaut quand la plage ferme avant (plages
    du marche activees) ; None si rien a raccourcir."""
    if not market_windows_enabled():
        return None
    closes = window_end(start)
    if closes is None:
        return None
    remaining = int((closes - start).total_seconds() // 60)
    if MIN_DURATION_MINUTES <= remaining < DEFAULT_DURATION_MINUTES:
        return remaining
    return None


def last_sale(seller) -> FlashSale | None:
    """Vente non annulee la plus recemment creee de la boutique."""
    return (
        FlashSale.objects.filter(owner=seller)
        .exclude(status=FlashSaleStatus.CANCELLED)
        .order_by("-created_at", "-pk")
        .first()
    )


def default_zone(seller) -> str:
    """Zone de la derniere vente, sinon zones de la boutique (200 caracteres)."""
    sale = last_sale(seller)
    zone = (sale.delivery_zone if sale else "") or seller.delivery_zones or ""
    return zone[:ZONE_MAX_LENGTH]
