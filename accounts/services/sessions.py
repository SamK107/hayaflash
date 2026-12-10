"""Fermeture des sessions d'un compte (F-194)."""

from __future__ import annotations

from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.models import Session
from django.utils import timezone


def close_other_sessions(user, keep_session_key: str | None) -> int:
    """Supprime toutes les sessions ouvertes de ``user`` sauf ``keep_session_key``.

    Les sessions sont en base (moteur par defaut) et ne portent pas de colonne
    utilisateur : il faut decoder chaque session non expiree.
    """
    user_id = str(user.pk)
    sessions = Session.objects.filter(expire_date__gt=timezone.now())
    if keep_session_key:
        sessions = sessions.exclude(session_key=keep_session_key)
    keys = [s.session_key for s in sessions.iterator() if s.get_decoded().get(SESSION_KEY) == user_id]
    Session.objects.filter(session_key__in=keys).delete()
    return len(keys)
