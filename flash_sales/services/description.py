"""Description automatique d'une vente (spec lot B § 3.3 et § 4.2).

Le texte est enregistre dans FlashSale.description : page publique, balise meta,
lecture vocale et API le lisent deja. Il n'est ecrit que pour une vente
``description_auto``, encore programmee ou en cours, et avec l'interrupteur
HAYAFLASH_ASSISTED_SALE.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from flash_sales.models import FlashSale, FlashSaleStatus
from products.services.crud import products_for_sale

logger = logging.getLogger(__name__)

REFRESHABLE_STATUSES = (FlashSaleStatus.SCHEDULED, FlashSaleStatus.LIVE)


def assisted_sale_enabled() -> bool:
    return bool(getattr(settings, "HAYAFLASH_ASSISTED_SALE", False))


def _price(value) -> str:
    return f"{int(value):,}".replace(",", " ") + " F"


def resolve_edited_description(
    *, posted: str, shown: str | None, saved: str, saved_auto: bool
) -> tuple[str, bool]:
    """(texte, description_auto) apres une modification par le vendeur.

    ``shown`` est le texte affiche a l'ouverture de l'ecran : un produit ajoute
    entre-temps ne compte pas comme une modification. Texte vide : retour a
    l'automatique ; une vente qui n'avait deja pas de texte ne change pas.
    """

    def norm(text):
        return (text or "").replace("\r\n", "\n").strip()

    if norm(posted) == norm(saved if shown is None else shown):
        return saved, saved_auto
    if not norm(posted):
        return "", assisted_sale_enabled()
    return posted, False


def build_description(sale: FlashSale) -> str:
    """Nombre d'articles, prix, promo (seulement si un prix barre est affiche), zone."""
    sentences = []
    products = products_for_sale(sale)
    if products:
        total = len(products)
        prices = [p.price for p in products]
        if total == 1:
            sentences.append(f"1 article à {_price(prices[0])}.")
        elif min(prices) == max(prices):
            sentences.append(f"{total} articles à {_price(prices[0])}.")
        else:
            sentences.append(f"{total} articles à partir de {_price(min(prices))}.")

        promos = sum(1 for p in products if p.promo_discount)
        if promos and total == 1:
            sentences.append("En promo.")
        elif promos == total and total > 1:
            sentences.append("Tous en promo.")
        elif promos == 1:
            sentences.append("1 article en promo.")
        elif promos:
            sentences.append(f"{promos} articles en promo.")

    zone = (sale.delivery_zone or "").strip().rstrip(" .")
    if zone:
        sentences.append(f"Livraison à {zone}.")
    return " ".join(sentences)


def refresh_auto_description(sale_id: int) -> bool:
    """Recalcule la description d'une vente automatique. True si le texte a change."""
    if not assisted_sale_enabled():
        return False
    # Vente verrouillee : un texte ecrit a la main entre-temps (description_auto
    # redevenu faux) n'est pas ecrase. `save()` garde le signal de vidage du cache.
    with transaction.atomic():
        sale = (
            FlashSale.objects.select_for_update()
            .filter(
                pk=sale_id,
                description_auto=True,
                status__in=REFRESHABLE_STATUSES,
                end_time__gt=timezone.now(),
            )
            .first()
        )
        if sale is None:
            return False
        text = build_description(sale)
        if text == sale.description:
            return False
        sale.description = text
        sale.save(update_fields=["description", "updated_at"])
    return True


def refresh_auto_description_safely(sale_id: int) -> None:
    """Un echec du recalcul est journalise et ne fait jamais echouer l'appelant."""
    try:
        refresh_auto_description(sale_id)
    except Exception:
        logger.exception("Recalcul de la description de la vente %s impossible", sale_id)
