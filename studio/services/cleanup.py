"""Conservation (SPEC_09 §7) : originaux et images appliquees gardes ; le reste est purge.

- creations ignorees (« Ignorer ») non appliquees : supprimees apres 24 h ;
- creations jamais appliquees a un produit : supprimees apres 90 jours ;
- traitements en echec : supprimes apres 24 h.
Un `StudioAsset` (original) n'est JAMAIS supprime ici.
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from ..models import StudioCreation, StudioJob

TEMP_HOURS = 24
UNUSED_DAYS = 90


def _delete_creations(qs) -> int:
    n = 0
    for c in qs:
        c.image.delete(save=False)
        c.delete()
        n += 1
    return n


def run(now=None) -> dict:
    now = now or timezone.now()
    unapplied = StudioCreation.objects.filter(applied_media__isnull=True)
    temp = _delete_creations(
        unapplied.filter(review=StudioCreation.Review.IGNORED, reviewed_at__lt=now - timedelta(hours=TEMP_HOURS))
    )
    old = _delete_creations(unapplied.filter(created_at__lt=now - timedelta(days=UNUSED_DAYS)))
    failed, _ = StudioJob.objects.filter(
        status=StudioJob.Status.FAILED, created_at__lt=now - timedelta(hours=TEMP_HOURS)
    ).delete()
    return {"ignored": temp, "unused": old, "failed_jobs": failed}
