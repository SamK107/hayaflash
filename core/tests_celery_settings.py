"""Worker : pas d'avertissement « broker_connection_retry » au demarrage."""

from __future__ import annotations

from pathlib import Path

from django.test import SimpleTestCase

BASE_SETTINGS = Path(__file__).resolve().parents[1] / "config" / "settings" / "base.py"


class BrokerRetryOnStartupTests(SimpleTestCase):
    def test_retry_on_startup_is_explicit(self):
        """test.py ne derive pas de base.py : on lit le fichier de reference."""
        self.assertRegex(
            BASE_SETTINGS.read_text(encoding="utf-8"),
            r"(?m)^CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True$",
        )
