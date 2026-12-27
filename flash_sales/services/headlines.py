"""Accroches de vente (spec lot F).

Une accroche n'est proposee que si elle est vraie pour la vente : type de
produits, cliente visee, condition sur la date de la vente ou le prix barre.
La liste est reglee dans l'admin (table SaleHeadline). Rien n'est actif sans
HAYAFLASH_HEADLINES **et** HAYAFLASH_ASSISTED_SALE.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from django.conf import settings

from flash_sales.models import HeadlineCondition, SaleHeadline
from flash_sales.services.description import assisted_sale_enabled
from flash_sales.services.phrases import NIGHT_ENDS, is_today, moment_for, sale_day

UNKNOWN_CATEGORIES = ("", "autre")


def headlines_enabled() -> bool:
    return assisted_sale_enabled() and bool(getattr(settings, "HAYAFLASH_HEADLINES", False))


@dataclass(frozen=True)
class HeadlineContext:
    """Ce qu'on sait de la vente. ``start`` None : date pas encore choisie."""

    category: str
    start: datetime | None
    now: datetime
    struck_price: bool = False
    for_man: bool = False


def _condition_holds(condition: str, ctx: HeadlineContext) -> bool:
    if condition in (HeadlineCondition.ALWAYS, HeadlineCondition.MANUAL):
        return True
    if condition == HeadlineCondition.STRUCK_PRICE:
        return ctx.struck_price
    if ctx.start is None:
        return False
    if condition == HeadlineCondition.WEEKEND:
        return sale_day(ctx.start).weekday() >= 5
    if condition == HeadlineCondition.MORNING:
        return moment_for(ctx.start) == "matin"
    if condition == HeadlineCondition.TONIGHT:
        # Le soir de la vente, dit le jour meme ; une vente commencee est « ce soir ».
        return moment_for(ctx.start) == "soir" and (
            ctx.start <= ctx.now or is_today(ctx.start, ctx.now)
        )
    return False


def is_true(headline: SaleHeadline, ctx: HeadlineContext) -> bool:
    allowed = headline.categories
    if allowed and ctx.category not in allowed:
        return False
    if headline.for_women and (ctx.for_man or ctx.category in UNKNOWN_CATEGORIES):
        return False
    return _condition_holds(headline.condition, ctx)


def all_headlines() -> list[SaleHeadline]:
    return list(SaleHeadline.objects.all())


def _true_entries(entries, ctx) -> list[SaleHeadline]:
    return [h for h in entries if h.is_active and is_true(h, ctx)]


def default_headline(entries, ctx, *, after: str | None = None, avoid=()) -> str | None:
    """L'accroche proposee d'office : la suivante de la liste apres ``after``.

    Jamais une « au choix seulement ». ``after`` et ``avoid`` sont evites tant
    qu'une autre est possible. None si aucune ne convient.
    """
    texts = [h.text for h in entries]
    wanted = [h.text for h in _true_entries(entries, ctx) if h.condition != HeadlineCondition.MANUAL]
    if not wanted:
        return None
    start = texts.index(after) + 1 if after in texts else 0
    rotation = [t for t in texts[start:] + texts[:start] if t in wanted]
    others = [t for t in rotation if t != after]
    preferred = [t for t in others if t not in avoid]
    return (preferred or others or rotation)[0]


def headline_choices(entries, ctx, *, last: str | None = None) -> list[str]:
    """Les accroches des fleches, celle proposee d'office en premier."""
    first = default_headline(entries, ctx, after=last)
    if first is None:
        return []
    texts = [h.text for h in _true_entries(entries, ctx)]
    at = texts.index(first)
    return texts[at:] + texts[:at]


def step_headline(entries, ctx, current: str, direction: int) -> str | None:
    """Fleche de la page de vente : l'accroche suivante (1) ou precedente (-1)."""
    texts = [h.text for h in _true_entries(entries, ctx)]
    if not texts:
        return None
    if current not in texts:
        return texts[0] if direction > 0 else texts[-1]
    return texts[(texts.index(current) + direction) % len(texts)]
