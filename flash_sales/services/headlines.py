"""Accroches de vente (spec lot F).

Une accroche n'est proposee que si elle est vraie pour la vente : type de
produits, cliente visee, condition sur la date de la vente ou le prix barre.
La liste est reglee dans l'admin (table SaleHeadline). Rien n'est actif sans
HAYAFLASH_HEADLINES **et** HAYAFLASH_ASSISTED_SALE.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone

from core.models import AuditLog, audit
from flash_sales.models import FlashSale, HeadlineCondition, SaleHeadline
from flash_sales.services.description import REFRESHABLE_STATUSES, assisted_sale_enabled
from flash_sales.services.phrases import (
    is_today,
    moment_for,
    sale_day,
    title_proposals,
)
from products.models import FlashSaleProduct
from products.services.crud import promo_discount_percent

logger = logging.getLogger(__name__)

UNKNOWN_CATEGORIES = ("", "autre")
REPLACED_ACTION = "flash_sale.headline_replaced"
TYPED_ACTION = "flash_sale.title_typed"  # titre ecrit a la main
TURNED_ACTION = "flash_sale.headline_turned"  # accroche choisie avec les fleches
HISTORY_DEPTH = 20


def headlines_enabled() -> bool:
    return assisted_sale_enabled() and bool(getattr(settings, "HAYAFLASH_HEADLINES", False))


@dataclass(frozen=True)
class HeadlineContext:
    """Ce qu'on sait de la vente. ``start`` None : date pas encore choisie.

    Jamais le moment de la creation : les conditions portent sur la vente.
    """

    category: str
    start: datetime | None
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
        return moment_for(ctx.start) == "soir"  # 17 h et apres, nuit comprise
    if condition == HeadlineCondition.FRIDAY:
        return sale_day(ctx.start).weekday() == 4
    return False


def _in_dates(headline: SaleHeadline, ctx: HeadlineContext) -> bool:
    if ctx.start is None or not (headline.date_from and headline.date_to):
        return False
    return headline.date_from <= sale_day(ctx.start) <= headline.date_to


def is_true(headline: SaleHeadline, ctx: HeadlineContext) -> bool:
    allowed = headline.categories
    if allowed and ctx.category not in allowed:
        return False
    if headline.for_women and (ctx.for_man or ctx.category in UNKNOWN_CATEGORIES):
        return False
    if headline.condition == HeadlineCondition.DATES:
        return _in_dates(headline, ctx)
    return _condition_holds(headline.condition, ctx)


def all_headlines() -> list[SaleHeadline]:
    """Liste illisible : vide (titres du lot B), jamais d'erreur a la publication."""
    try:
        with transaction.atomic():
            return list(SaleHeadline.objects.all())
    except DatabaseError:
        logger.exception("Liste des accroches illisible")
        return []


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


def product_facts(sale) -> dict[str, bool]:
    """Ce que les produits actifs de la vente disent aux conditions."""
    rows = FlashSaleProduct.objects.filter(
        flash_sale=sale, is_active=True, product__is_active=True
    ).values_list("product__price", "promo_price", "product__characteristics")
    shown = getattr(settings, "HAYAFLASH_PROMO_DISPLAY", True)
    struck = for_man = False
    for price, promo, characteristics in rows:
        struck = struck or bool(shown and promo_discount_percent(price, promo))
        for_man = for_man or (characteristics or {}).get("pour_qui") == "Homme"
    return {"struck_price": struck, "for_man": for_man}


def context_for_sale(sale) -> HeadlineContext:
    return HeadlineContext(
        category=sale.effective_category,
        start=sale.start_time,
        **product_facts(sale),
    )


def shop_titles(seller, *, exclude_pk=None) -> list[str]:
    """Derniers titres de la boutique, du plus recent au plus ancien."""
    sales = FlashSale.objects.filter(owner=seller)
    if exclude_pk:
        sales = sales.exclude(pk=exclude_pk)
    return list(sales.order_by("-created_at", "-pk").values_list("title", flat=True)[:HISTORY_DEPTH])


def last_used(entries, titles) -> str | None:
    """Derniere accroche de la liste parmi ``titles``."""
    texts = {h.text for h in entries}
    return next((t for t in titles if t in texts), None)


def _lot_b_title(sale, now) -> str:
    start = sale.start_time
    return title_proposals(
        sale.effective_category, moment_for(start), sale_day(start), today=is_today(start, now)
    )[0]


def _last_title_event(sale_id: int) -> AuditLog | None:
    """Derniere decision sur le titre : ecrit, tourne aux fleches ou remplace."""
    return (
        AuditLog.objects.filter(
            entity_type="FlashSale",
            entity_id=sale_id,
            action__in=(TYPED_ACTION, TURNED_ACTION, REPLACED_ACTION),
        )
        .order_by("-timestamp", "-pk")
        .first()
    )


def record_typed_title(sale) -> None:
    """A appeler quand une personne a ecrit le titre : il ne sera plus remplace,
    meme identique a une accroche (pas de colonne sur la vente : journal d'audit)."""
    if headlines_enabled():
        audit(TYPED_ACTION, entity_type="FlashSale", entity_id=sale.pk, title=sale.title)


def _was_typed(sale) -> bool:
    event = _last_title_event(sale.pk)
    return bool(
        event and event.action == TYPED_ACTION and event.metadata.get("title") == sale.title
    )


def replace_false_headline(sale_id: int) -> bool:
    """Remplace le titre d'une vente s'il vient de la liste et n'est plus vrai.

    Un titre ecrit a la main (absent de la liste, ou note par
    ``record_typed_title``) et une vente terminee ou annulee ne changent jamais. True si le titre a change.
    """
    if not headlines_enabled():
        return False
    now = timezone.now()
    with transaction.atomic():
        sale = (
            FlashSale.objects.select_for_update()
            .filter(pk=sale_id, status__in=REFRESHABLE_STATUSES, end_time__gt=now)
            .first()
        )
        if sale is None:
            return False
        entries = all_headlines()
        current = next((h for h in entries if h.text == sale.title), None)
        if current is None:
            return False
        ctx = context_for_sale(sale)
        if is_true(current, ctx) or _was_typed(sale):
            return False
        old = sale.title
        previous = shop_titles(sale.owner_id, exclude_pk=sale.pk)
        sale.title = default_headline(
            entries, ctx, after=old, avoid=previous[:1]
        ) or _lot_b_title(sale, now)
        sale.save(update_fields=["title", "updated_at"])
        audit(
            REPLACED_ACTION,
            entity_type="FlashSale",
            entity_id=sale.pk,
            old_title=old,
            new_title=sale.title,
        )
    return True


def replace_false_headline_safely(sale_id: int) -> None:
    """Un echec est journalise et ne fait jamais echouer l'enregistrement d'origine."""
    try:
        replace_false_headline(sale_id)
    except Exception:
        logger.exception("Remplacement de l'accroche de la vente %s impossible", sale_id)


def replacement_notice(sale) -> str:
    """Message a la vendeuse tant que le titre pose par le remplacement est en place."""
    entry = _last_title_event(sale.pk)
    if (
        entry is None
        or entry.action != REPLACED_ACTION  # un choix volontaire efface le message
        or entry.metadata.get("new_title") != sale.title
    ):
        return ""
    return (
        f"L'accroche « {entry.metadata.get('old_title')} » n'était plus vraie : "
        f"remplacée par « {sale.title} »."
    )


def turn_headline(sale_id: int, direction: int) -> bool:
    """Fleche de la page de vente : geste volontaire de la vendeuse. Le lien
    public (slug) ne change pas. False pour une vente terminee ou annulee."""
    now = timezone.now()
    with transaction.atomic():
        sale = (
            FlashSale.objects.select_for_update()
            .filter(pk=sale_id, status__in=REFRESHABLE_STATUSES, end_time__gt=now)
            .first()
        )
        if sale is None:
            return False
        title = step_headline(all_headlines(), context_for_sale(sale), sale.title, direction)
        if title is None or title == sale.title:
            return False
        sale.title = title
        sale.save(update_fields=["title", "updated_at"])
        audit(TURNED_ACTION, entity_type="FlashSale", entity_id=sale.pk, title=title)
    return True
