"""Quota quotidien et limites de lot (SPEC_09 §7). Le staff n'a aucune limite."""

from __future__ import annotations

from django.utils import timezone

from ..models import StudioJob, StudioSettings


class QuotaExceeded(Exception):
    pass


def used_today(shop) -> int:
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return StudioJob.objects.filter(shop=shop, created_at__gte=start).count()


def remaining_today(shop, *, is_staff: bool) -> int | None:
    if is_staff:
        return None
    return max(StudioSettings.get().daily_limit_per_shop - used_today(shop), 0)


def check_quota(shop, *, is_staff: bool, count: int = 1) -> None:
    left = remaining_today(shop, is_staff=is_staff)
    if left is not None and left < count:
        raise QuotaExceeded(
            f"Tu as atteint la limite de {StudioSettings.get().daily_limit_per_shop} traitements pour aujourd'hui. "
            "Reviens demain."
        )
