"""« Mes lots » : les derniers lots d'import de la boutique et ce qu'il reste a trier dedans."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db.models import Max

from ..models import StudioAsset, StudioCreation

LOTS_SHOWN = 20


@dataclass(frozen=True)
class LotSummary:
    token: UUID
    created_at: datetime
    total: int
    to_sort: int


def _to_sort(asset: StudioAsset) -> bool:
    """Photo pas encore traitee, ou dont le resultat attend encore « Garder » / « Ignorer »."""
    photos = [c for c in asset.creations.all() if c.kind == StudioCreation.Kind.PHOTO]
    return not photos or photos[0].review == StudioCreation.Review.PENDING


def recent_lots(shop, limit: int = LOTS_SHOWN) -> list[LotSummary]:
    latest = (
        StudioAsset.objects.filter(shop=shop, batch__isnull=False)
        .values("batch")
        .annotate(last=Max("created_at"))
        .order_by("-last")[:limit]
    )
    order = {row["batch"]: row["last"] for row in latest}
    if not order:
        return []
    grouped: dict = {}
    assets = StudioAsset.objects.filter(shop=shop, batch__in=list(order)).prefetch_related("creations")
    for asset in assets:
        grouped.setdefault(asset.batch, []).append(asset)
    lots = [
        LotSummary(token=token, created_at=last, total=len(grouped[token]), to_sort=sum(_to_sort(a) for a in grouped[token]))
        for token, last in order.items()
        if token in grouped
    ]
    return sorted(lots, key=lambda lot: lot.created_at, reverse=True)
