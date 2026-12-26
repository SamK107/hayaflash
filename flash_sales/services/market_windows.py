"""Plages d'ouverture du marche (spec lot B § 6.1).

Les plages se reglent dans l'admin (table MarketWindow) ; sans plage active, les
valeurs de depart servent. Heures du fuseau du projet (Africa/Bamako). Une fin a
00:00 signifie minuit a la fin de la journee. La regle n'est appliquee que si
HAYAFLASH_MARKET_WINDOWS_ENABLED est vrai ; les boutons « Quand ? » suivent les
plages dans tous les cas.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

DEFAULT_WINDOWS = ((time(9, 0), time(12, 0)), (time(17, 0), time(0, 0)))


def market_windows_enabled() -> bool:
    return bool(getattr(settings, "HAYAFLASH_MARKET_WINDOWS_ENABLED", False))


def active_windows() -> list[tuple[time, time]]:
    from flash_sales.models import MarketWindow

    windows = list(
        MarketWindow.objects.filter(is_active=True)
        .order_by("start_time", "end_time")
        .values_list("start_time", "end_time")
    )
    return windows or list(DEFAULT_WINDOWS)


def _bounds(day: date, start: time, end: time) -> tuple[datetime, datetime]:
    end_day = day + timedelta(days=1) if end == time(0, 0) else day
    return (
        timezone.make_aware(datetime.combine(day, start)),
        timezone.make_aware(datetime.combine(end_day, end)),
    )


def window_end(start: datetime) -> datetime | None:
    """Fin de la plage qui contient ce debut (plages qui se recoupent : la
    fermeture la plus tardive), ou None hors plage."""
    day = timezone.localtime(start).date()
    bounds = (_bounds(day, window_start, end) for window_start, end in active_windows())
    return max((closes for opens, closes in bounds if opens <= start < closes), default=None)


def fits_market(start: datetime, end: datetime) -> bool:
    """La vente tient entierement dans une plage."""
    closes = window_end(start)
    return closes is not None and end <= closes


def next_window_starts(now: datetime, count: int = 3) -> list[datetime]:
    """Les prochains debuts de plage, strictement apres ``now``."""
    today = timezone.localtime(now).date()
    windows = active_windows()
    starts = {
        _bounds(today + timedelta(days=offset), window_start, end)[0]
        for offset in range(count + 1)
        for window_start, end in windows
    }
    return sorted(start for start in starts if start > now)[:count]


def hour_label(value: time) -> str:
    """« 9 h », « 17 h 30 », « 00 h »."""
    hour = "00" if value.hour == 0 else str(value.hour)
    return f"{hour} h {value.minute:02d}" if value.minute else f"{hour} h"


def closed_message() -> str:
    spans = [f"de {hour_label(a)} à {hour_label(b)}" for a, b in active_windows()]
    listed = spans[0] if len(spans) == 1 else f"{', '.join(spans[:-1])} et {spans[-1]}"
    return f"Le marché est ouvert {listed}. La vente doit tenir dans une de ces plages."


def check_market_window(start_time: datetime, end_time: datetime) -> None:
    if not market_windows_enabled() or fits_market(start_time, end_time):
        return
    from flash_sales.services.rules import SaleRuleError  # import tardif : rules importe ce module

    raise SaleRuleError(closed_message())
