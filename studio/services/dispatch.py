"""Envoi des traitements au worker, et fin des traitements bloques.

Un job ne doit jamais rester « en attente » pour toujours : si l'envoi echoue (broker indisponible) il passe
en echec tout de suite ; s'il n'aboutit pas en STALE_AFTER (worker arrete, message perdu) il expire.
Dans les deux cas la vendeuse peut relancer la photo.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from ..models import StudioJob

logger = logging.getLogger(__name__)

# Large : un worker a un seul traitement a la fois, un gros lot attend plusieurs minutes.
STALE_AFTER = timedelta(minutes=15)

SEND_FAILED_MESSAGE = "Le traitement n'a pas pu démarrer. Réessaie dans quelques minutes."
STALE_MESSAGE = "Le traitement a pris trop de temps et a été arrêté. Tu peux le relancer."


def send(job: StudioJob) -> bool:
    """Envoie le job au worker. Faux si l'envoi echoue : le job est alors en echec."""
    from ..tasks import process_job

    try:
        process_job.delay(job.pk)
    except Exception:
        logger.exception("studio: envoi du traitement impossible (job %s)", job.pk)
        StudioJob.objects.filter(pk=job.pk, status=StudioJob.Status.PENDING).update(
            status=StudioJob.Status.FAILED, error_message=SEND_FAILED_MESSAGE, finished_at=timezone.now())
        return False
    return True


def expire_stale(shop) -> int:
    """Passe en echec les traitements de la boutique bloques depuis plus de STALE_AFTER."""
    now = timezone.now()
    limit = now - STALE_AFTER
    return StudioJob.objects.filter(
        Q(status=StudioJob.Status.PENDING, created_at__lt=limit)
        | Q(status=StudioJob.Status.PROCESSING, started_at__lt=limit),
        shop=shop,
    ).update(status=StudioJob.Status.FAILED, error_message=STALE_MESSAGE, finished_at=now)
