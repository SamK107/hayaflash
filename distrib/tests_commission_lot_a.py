"""Lot A : commission vente par vente, boutiques maison (docs/specs/LOT_A_SPEC.md)."""

from __future__ import annotations

from django.conf import settings
from django.test import SimpleTestCase


class SwitchTests(SimpleTestCase):
    def test_switches_are_off_by_default(self):
        self.assertFalse(settings.DISTRIB_COMMISSION_V2_ENABLED)
        self.assertFalse(settings.DISTRIB_CLIENT_NOTE_ENABLED)
