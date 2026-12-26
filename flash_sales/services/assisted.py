"""Valeurs proposees par la vente assistee (spec lot B § 3.1 et § 6.2)."""

from __future__ import annotations

from datetime import datetime

from django.db.models import Exists, OuterRef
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
from products.models import FlashSaleProduct

SLOT_VALUE_FORMAT = "%Y-%m-%dT%H:%M"
DEFAULT_DURATION_MINUTES = 60
MIN_DURATION_MINUTES = 15  # minimum de la duree personnalisee du formulaire
ZONE_MAX_LENGTH = 200


def _slot_label(start: datetime, now: datetime) -> str:
    """« Ce soir 20 h », « Demain 9 h », « Dimanche 20 h », « Dimanche 3, 20 h ».

    Un libelle ne designe qu'une date : le quantieme n'est ajoute qu'a une
    semaine ou plus, et « Demain soir » ne se dit pas apres minuit. Avant 5 h,
    l'heure se dit avec le soir de la veille.
    """
    local, here = timezone.localtime(start), timezone.localtime(now)
    hour = hour_label(local.time())
    if is_today(start, now):
        return f"{'Ce soir' if moment_for(start) == 'soir' else 'Aujourd' + chr(39) + 'hui'} {hour}"
    day = sale_day(start)
    night = local.hour < NIGHT_ENDS
    soir = " soir" if night else ""
    ahead = (day - here.date()).days
    if ahead == 1 and not (night and here.hour < NIGHT_ENDS):
        return f"Demain{soir} {hour}"
    name = WEEKDAYS[day.weekday()].capitalize()
    if ahead >= 7:
        number = "1er" if day.day == 1 else day.day
        return f"{name} {number}{soir}, {hour}"
    return f"{name}{soir} {hour}"


def upcoming_slots(now: datetime) -> list[tuple[str, str, datetime]]:
    """Boutons « Quand ? » : (valeur postee, libelle, debut)."""
    return [
        (timezone.localtime(start).strftime(SLOT_VALUE_FORMAT), _slot_label(start, now), start)
        for start in next_proposed_starts(now)
    ]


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


def last_sale_with_products(seller) -> FlashSale | None:
    """Source de « Refaire » : la derniere vente qui a un produit actif."""
    with_products = FlashSaleProduct.objects.filter(
        flash_sale=OuterRef("pk"), is_active=True, product__is_active=True
    )
    return (
        FlashSale.objects.filter(Exists(with_products), owner=seller)
        .exclude(status=FlashSaleStatus.CANCELLED)
        .order_by("-created_at", "-pk")
        .first()
    )


def default_zone(seller) -> str:
    """Zone de la derniere vente, sinon zones de la boutique (200 caracteres)."""
    sale = last_sale(seller)
    zone = (sale.delivery_zone if sale else "") or seller.delivery_zones or ""
    return zone[:ZONE_MAX_LENGTH]
