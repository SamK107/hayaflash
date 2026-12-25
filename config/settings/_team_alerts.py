"""Lecture de TEAM_ALERT_EMAILS (alertes internes à l'équipe)."""

from __future__ import annotations


def parse_email_list(raw: str) -> list[str]:
    """Adresses séparées par des virgules ; chaîne vide = alerte désactivée."""
    return [address.strip() for address in (raw or "").split(",") if address.strip()]
