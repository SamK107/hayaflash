"""Orchestration d'un traitement (SPEC_09 §6). Original jamais modifie ; echec => repli sur l'original."""

from __future__ import annotations

import logging
import time

from django.core.files.base import ContentFile
from django.utils import timezone

from ..models import Background, ShopBrandKit, StudioCreation, StudioJob
from ..providers.base import CutoutError
from . import images, quality

logger = logging.getLogger(__name__)

FALLBACK_MESSAGE = "Le détourage n'a pas marché : on a gardé ta photo d'origine."


def default_params(shop) -> dict:
    kit = ShopBrandKit.objects.filter(shop=shop).first()
    return {
        "background": kit.default_background if kit else Background.WHITE,
        "color": kit.primary_color if kit else "#FFFFFF",
        "shadow": True,
        "enhance": False,
        "fmt": "1:1",
        "cutout": True,
    }


def background_rgb(params: dict, shop) -> tuple[int, int, int]:
    bg = params.get("background")
    if bg == Background.WHITE:
        return (255, 255, 255)
    if bg == Background.BRAND:
        kit = ShopBrandKit.objects.filter(shop=shop).first()
        return images.parse_hex(kit.primary_color if kit else "#FFFFFF")
    return images.parse_hex(params.get("color", "#FFFFFF"))


def run_job(job_id: int, provider=None) -> StudioJob:
    job = StudioJob.objects.select_related("asset", "shop").get(pk=job_id)
    if job.status not in (StudioJob.Status.PENDING, StudioJob.Status.PROCESSING):
        return job
    job.status = StudioJob.Status.PROCESSING
    job.started_at = timezone.now()
    job.save(update_fields=["status", "started_at"])
    t0 = time.monotonic()
    params = {**default_params(job.shop), **(job.params or {})}
    try:
        with job.asset.original.open("rb") as fh:
            src = images.load_for_work(fh)
        cutout_ok = doubtful = False
        subject = images.opaque(src)
        if params.get("cutout", True):
            provider = provider or _default_provider()
            try:
                rgba = provider.cutout(src)
                if images.alpha_ratio(rgba) >= images.MIN_ALPHA_RATIO:
                    subject, cutout_ok = rgba, True
                    doubtful = _doubtful(rgba, job.pk)
            except CutoutError as exc:
                logger.warning("studio: detourage rate (job %s): %s", job.pk, exc)
        if params.get("enhance"):
            subject = images.enhance(subject)
        final = images.compose(
            subject,
            fmt=params["fmt"],
            background=background_rgb(params, job.shop),
            shadow=bool(params.get("shadow")) and cutout_ok,
        )
        creation = StudioCreation(
            shop=job.shop, asset=job.asset, job=job, fmt=params["fmt"], cutout_ok=cutout_ok,
            quality_warning=doubtful,
            product=job.asset.product,
        )
        creation.image.save("r.webp", ContentFile(images.encode(final, "webp")), save=False)
        creation.save()
        job.status = StudioJob.Status.DONE
        job.error_message = "" if cutout_ok or not params.get("cutout", True) else FALLBACK_MESSAGE
    except Exception as exc:  # jamais de 500 ni de perte : l'original reste intact
        logger.exception("studio: job %s en echec", job.pk)
        job.status = StudioJob.Status.FAILED
        job.error_message = "Impossible de traiter cette photo. Réessaie avec une autre photo."
        _ = exc
    job.duration_ms = int((time.monotonic() - t0) * 1000)
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error_message", "duration_ms", "finished_at"])
    return job


def _doubtful(rgba, job_id) -> bool:
    """Best-effort : une mesure en echec ne fait jamais echouer le traitement."""
    try:
        return quality.is_doubtful(rgba)
    except Exception:
        logger.exception("studio: mesure de qualite en echec (job %s)", job_id)
        return False


def _default_provider():
    from ..providers.local_provider import get_provider

    return get_provider()
