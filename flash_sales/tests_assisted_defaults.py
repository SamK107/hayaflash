"""Valeurs par defaut de la vente assistee (spec lot B § 3.1 et § 6.2)."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.test import override_settings
from django.utils import timezone

from flash_sales.models import FlashSaleStatus, MarketWindow
from flash_sales.services.assisted import (
    default_zone,
    last_sale,
    shortened_minutes,
    upcoming_slots,
)
from flash_sales.tests_rules import RulesBase

NOW = timezone.make_aware(datetime(2026, 12, 21, 10, 0))  # lundi 10 h


def at(day_offset, hour, minute=0):
    day = NOW + timedelta(days=day_offset)
    return day.replace(hour=hour, minute=minute)


class SlotTests(RulesBase):
    def test_next_window_starts_with_labels(self):
        self.assertEqual(
            upcoming_slots(NOW),
            [
                ("2026-12-21T17:00", "Aujourd'hui 17 h", at(0, 17)),
                ("2026-12-22T09:00", "Demain 9 h", at(1, 9)),
                ("2026-12-22T17:00", "Demain 17 h", at(1, 17)),
            ],
        )

    def test_later_days_are_named(self):
        MarketWindow.objects.create(start_time=time(9, 30), end_time=time(12))
        self.assertEqual(
            [label for _, label, _ in upcoming_slots(NOW)],
            ["Demain 9 h 30", "Mercredi 9 h 30", "Jeudi 9 h 30"],
        )

    def test_shortened_only_when_switch_on_and_window_too_short(self):
        start = at(0, 11, 30)
        self.assertIsNone(shortened_minutes(start))
        with override_settings(HAYAFLASH_MARKET_WINDOWS_ENABLED=True):
            self.assertEqual(shortened_minutes(start), 30)
            self.assertIsNone(shortened_minutes(at(0, 9)))  # l'heure entiere tient
            self.assertIsNone(shortened_minutes(at(0, 11, 50)))  # moins de 15 min
            self.assertIsNone(shortened_minutes(at(0, 14)))  # hors plage : refus normal


class DefaultsTests(RulesBase):
    def test_last_sale_ignores_cancelled_and_other_shops(self):
        self.assertIsNone(last_sale(self.seller))
        kept = self._sale(start=at(1, 9), title="Gardee")
        self._sale(start=at(2, 9), title="Annulee", status=FlashSaleStatus.CANCELLED)
        self.assertEqual(last_sale(self.seller), kept)

    def test_default_zone_last_sale_then_shop_zones_truncated_to_200(self):
        self.assertEqual(default_zone(self.seller), "")
        self.seller.delivery_zones = "Z" * 300
        self.seller.save()
        self.assertEqual(default_zone(self.seller), "Z" * 200)
        self._sale(start=at(1, 9), delivery_zone="ACI 2000")
        self.assertEqual(default_zone(self.seller), "ACI 2000")

    def test_default_zone_when_last_sale_has_none(self):
        self.seller.delivery_zones = "Bamako"
        self.seller.save()
        self._sale(start=at(1, 9))
        self.assertEqual(default_zone(self.seller), "Bamako")
