"""Plages d'ouverture du marche (spec lot B § 6.1).

Les plages se reglent dans l'admin (grille MarketWindow : ouverture, fermeture,
heure proposee, jours) ; sans plage active, les valeurs de depart servent. Heures
du fuseau du projet (Africa/Bamako). Une fin a 00:00 signifie minuit a la fin de
la journee. La regle n'est appliquee que si HAYAFLASH_MARKET_WINDOWS_ENABLED est
vrai (coupe-circuit) et que l'admin n'a pas coche « Marché libre 24 h/24 » ; les
boutons « Quand ? » suivent les heures proposees dans tous les cas.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import NamedTuple

from django.conf import settings
from django.utils import timezone

MIDNIGHT = time(0, 0)
ALL_DAYS = frozenset(range(7))


class Window(NamedTuple):
    start: time
    end: time
    proposed: time
    days: frozenset  # jours de date.weekday()


DEFAULT_WINDOWS = (
    Window(time(9, 0), time(12, 0), time(9, 0), ALL_DAYS),
    Window(time(17, 0), MIDNIGHT, time(20, 0), ALL_DAYS),
)


def market_windows_enabled() -> bool:
    if not getattr(settings, "HAYAFLASH_MARKET_WINDOWS_ENABLED", False):
        return False
    from flash_sales.models import MarketSettings

    return not MarketSettings.objects.filter(free_market=True).exists()


def active_grid() -> list[Window]:
    """Lignes actives ayant au moins un jour ; sinon les valeurs de depart."""
    from flash_sales.models import MarketWindow

    windows = []
    for row in MarketWindow.objects.filter(is_active=True).order_by("start_time", "end_time"):
        days = frozenset(i for i, field in enumerate(row.DAY_FIELDS) if getattr(row, field))
        if days:
            proposed = row.proposed_time or row.start_time
            windows.append(Window(row.start_time, row.end_time, proposed, days))
    return windows or list(DEFAULT_WINDOWS)


def active_windows() -> list[tuple[time, time]]:
    return [(window.start, window.end) for window in active_grid()]


def _of_day(windows: list[Window], day: date) -> list[Window]:
    return [window for window in windows if day.weekday() in window.days]


def _aware(day: date, value: time) -> datetime:
    return timezone.make_aware(datetime.combine(day, value))


def _bounds(day: date, start: time, end: time) -> tuple[datetime, datetime]:
    end_day = day + timedelta(days=1) if end == MIDNIGHT else day
    return _aware(day, start), _aware(end_day, end)


def window_end(start: datetime) -> datetime | None:
    """Fin de la plage qui contient ce debut (plages qui se recoupent : la
    fermeture la plus tardive), ou None hors plage."""
    day = timezone.localtime(start).date()
    bounds = (_bounds(day, w.start, w.end) for w in _of_day(active_grid(), day))
    return max((closes for opens, closes in bounds if opens <= start < closes), default=None)


def fits_market(start: datetime, end: datetime) -> bool:
    """La vente tient entierement dans une plage."""
    closes = window_end(start)
    return closes is not None and end <= closes


def _upcoming(now: datetime, count: int, pick) -> list[datetime]:
    """Les ``count`` prochains instants ``pick(window)``, strictement apres ``now``.
    Une plage d'un seul jour par semaine impose de regarder ``count`` semaines."""
    today = timezone.localtime(now).date()
    windows = active_grid()
    found: set[datetime] = set()
    for offset in range(7 * count + 1):
        day = today + timedelta(days=offset)
        for window in _of_day(windows, day):
            value = pick(window)
            if value is not None and _aware(day, value) > now:
                found.add(_aware(day, value))
        if len(found) >= count:
            break
    return sorted(found)[:count]


def next_window_starts(now: datetime, count: int = 3) -> list[datetime]:
    """Les prochains debuts de plage."""
    return _upcoming(now, count, lambda window: window.start)


def _proposed_inside(window: Window) -> time | None:
    inside = window.start <= window.proposed and (
        window.end == MIDNIGHT or window.proposed < window.end
    )
    return window.proposed if inside else None


def next_proposed_starts(now: datetime, count: int = 3) -> list[datetime]:
    """Les prochaines heures proposees (boutons « Quand ? ») ; une heure hors de
    sa plage n'est jamais proposee."""
    return _upcoming(now, count, _proposed_inside)


def hour_label(value: time) -> str:
    """« 9 h », « 17 h 30 », « 00 h »."""
    hour = "00" if value.hour == 0 else str(value.hour)
    return f"{hour} h {value.minute:02d}" if value.minute else f"{hour} h"


def closed_message(day: date) -> str:
    """Horaires du jour demande, ou jour ferme."""
    spans = [f"de {hour_label(w.start)} à {hour_label(w.end)}" for w in _of_day(active_grid(), day)]
    if not spans:
        return "Le marché est fermé ce jour-là. Choisis un autre jour."
    listed = spans[0] if len(spans) == 1 else f"{', '.join(spans[:-1])} et {spans[-1]}"
    return f"Le marché est ouvert {listed}. La vente doit tenir dans une de ces plages."


def check_market_window(start_time: datetime, end_time: datetime) -> None:
    if not market_windows_enabled() or fits_market(start_time, end_time):
        return
    from flash_sales.services.rules import SaleRuleError  # import tardif : rules importe ce module

    raise SaleRuleError(closed_message(timezone.localtime(start_time).date()))
