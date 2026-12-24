"""Indicateurs HayaStudio (equipe) : boutiques actives, creations, images appliquees, temps moyen, echecs."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Avg, Count
from django.utils import timezone

from ..models import StudioCreation, StudioJob


def indicators(days: int = 30) -> dict:
    since = timezone.now() - timedelta(days=days)
    jobs = StudioJob.objects.filter(created_at__gte=since)
    creations = StudioCreation.objects.filter(created_at__gte=since)
    done = jobs.filter(status=StudioJob.Status.DONE)
    return {
        "days": days,
        "active_shops": jobs.values("shop").distinct().count(),
        "jobs": jobs.count(),
        "creations": creations.count(),
        "posters": creations.filter(kind=StudioCreation.Kind.POSTER).count(),
        "applied": creations.filter(applied_media__isnull=False).count(),
        "avg_seconds": round((done.aggregate(a=Avg("duration_ms"))["a"] or 0) / 1000, 1),
        "failed": jobs.filter(status=StudioJob.Status.FAILED).count(),
        "fallbacks": creations.filter(kind=StudioCreation.Kind.PHOTO, cutout_ok=False).count(),
        "top_shops": list(
            jobs.values("shop__business_name", "shop__seller_code").annotate(n=Count("id")).order_by("-n")[:5]
        ),
    }
