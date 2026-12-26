"""Lot A : commission vente par vente, boutiques maison (docs/specs/LOT_A_SPEC.md)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from distrib.tests_models import make_distributor


class SwitchTests(SimpleTestCase):
    def test_switches_are_off_by_default(self):
        self.assertFalse(settings.DISTRIB_COMMISSION_V2_ENABLED)
        self.assertFalse(settings.DISTRIB_CLIENT_NOTE_ENABLED)


class SmallSaleFieldsTests(TestCase):
    def test_new_distributor_has_small_threshold_defaults(self):
        d = make_distributor()
        d.refresh_from_db()
        self.assertEqual((d.commission_small_threshold, d.commission_min_small), (Decimal("3000"), Decimal("100")))
        self.assertIsNone(d.pilot_until)
