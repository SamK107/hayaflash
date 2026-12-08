"""F-184 : ce qu'une page doit surveiller pour se mettre a jour a l'heure dite."""

from __future__ import annotations

from django.utils import timezone


def _marks(signature: str, moments) -> dict[str, str]:
    now = timezone.now()
    times = sorted({int(m.timestamp() * 1000) for m in moments if m > now})
    return {"signature": signature, "times": ",".join(str(t) for t in times)}


def shop_refresh(active_sales, upcoming_sales) -> dict[str, str]:
    """Boutique publique : fin des ventes en cours, ouverture des ventes programmees."""
    signature = "L{};U{}".format(
        "-".join(str(s.pk) for s in active_sales),
        "-".join(str(s.pk) for s in upcoming_sales),
    )
    return _marks(signature, [s.end_time for s in active_sales] + [s.start_time for s in upcoming_sales])


def seller_sale_refresh(sale) -> dict[str, str]:
    """Detail vendeur : seuls les etats « a venir » et « en direct » changent avec l'heure."""
    from flash_sales.services.ordering import (
        SELLER_STATE_LIVE,
        SELLER_STATE_UPCOMING,
        seller_sale_state,
    )

    state = seller_sale_state(sale)
    if state not in (SELLER_STATE_UPCOMING, SELLER_STATE_LIVE):
        return _marks(state, [])
    return _marks(state, [sale.start_time, sale.end_time])
