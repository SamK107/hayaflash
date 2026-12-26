"""Plages d'ouverture du marche (spec lot B § 6.1)."""

from __future__ import annotations

from datetime import time, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.models import FlashSale, FlashSaleStatus, MarketWindow, SaleOpeningRefused
from flash_sales.services.crud import clone_flash_sale, create_flash_sale, update_flash_sale
from flash_sales.services.market_windows import (
    active_windows,
    check_market_window,
    fits_market,
    next_window_starts,
    window_end,
)
from flash_sales.services.rules import SaleRuleError
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_rules import RulesBase, _future_day, _set_plan
from subscriptions.models import Plan

ON = override_settings(HAYAFLASH_MARKET_WINDOWS_ENABLED=True)
MESSAGE = (
    "Le marché est ouvert de 9 h à 12 h et de 17 h à 00 h. "
    "La vente doit tenir dans une de ces plages."
)


def at(day, hour, minute=0):
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)


class FitsMarketTests(TestCase):
    def setUp(self):
        self.day = _future_day(5)

    def _fits(self, start, minutes):
        return fits_market(start, start + timedelta(minutes=minutes))

    def test_defaults_when_table_empty(self):
        self.assertEqual(active_windows(), [(time(9), time(12)), (time(17), time(0))])
        self.assertTrue(self._fits(at(self.day, 9), 60))
        self.assertTrue(self._fits(at(self.day, 23), 60))  # finit a minuit
        for hour, minute in [(12, 30), (16, 30), (0, 30), (8, 59)]:
            with self.subTest(hour=hour, minute=minute):
                self.assertFalse(self._fits(at(self.day, hour, minute), 30))
        self.assertFalse(self._fits(at(self.day, 23, 30), 60))  # deborde sur le lendemain

    def test_sale_must_fit_entirely(self):
        self.assertTrue(self._fits(at(self.day, 11, 30), 30))
        self.assertFalse(self._fits(at(self.day, 11, 30), 60))

    def test_admin_windows_replace_defaults(self):
        MarketWindow.objects.create(start_time=time(13), end_time=time(15))
        self.assertEqual(active_windows(), [(time(13), time(15))])
        self.assertTrue(self._fits(at(self.day, 13), 60))
        self.assertFalse(self._fits(at(self.day, 9), 60))

    def test_inactive_window_ignored(self):
        MarketWindow.objects.create(start_time=time(13), end_time=time(15))
        MarketWindow.objects.create(start_time=time(7), end_time=time(8), is_active=False)
        self.assertEqual(active_windows(), [(time(13), time(15))])

    def test_no_active_window_keeps_defaults(self):
        MarketWindow.objects.create(start_time=time(7), end_time=time(8), is_active=False)
        self.assertEqual(active_windows(), [(time(9), time(12)), (time(17), time(0))])

    def test_window_must_end_after_it_starts(self):
        with self.assertRaises(ValidationError):
            MarketWindow(start_time=time(15), end_time=time(13)).full_clean()
        MarketWindow(start_time=time(17), end_time=time(0)).full_clean()  # minuit

    def test_next_window_starts_order_and_skips_past(self):
        day = self.day
        tomorrow = day + timedelta(days=1)
        self.assertEqual(
            next_window_starts(at(day, 10)), [at(day, 17), at(tomorrow, 9), at(tomorrow, 17)]
        )
        self.assertEqual(next_window_starts(at(day, 8)), [at(day, 9), at(day, 17), at(tomorrow, 9)])
        self.assertEqual(next_window_starts(at(day, 17))[0], at(tomorrow, 9))  # 17 h pile : passe

    def test_switch_off_accepts_any_time(self):
        start = at(self.day, 3)
        check_market_window(start, start + timedelta(hours=1))

    @ON
    def test_switch_on_refuses_with_configured_hours(self):
        start = at(self.day, 13)
        with self.assertRaises(SaleRuleError) as cm:
            check_market_window(start, start + timedelta(hours=1))
        self.assertEqual(cm.exception.messages, [MESSAGE])


class MarketRuleTests(RulesBase):
    def setUp(self):
        super().setUp()
        _set_plan(self.seller, Plan.PRO)
        self.day = _future_day(5)

    def _create(self, start, hours=1):
        return create_flash_sale(
            owner=self.seller, title="Vente", start_time=start, end_time=start + timedelta(hours=hours)
        )

    def test_switch_off_accepts_any_time(self):
        self._create(at(self.day, 14))

    @ON
    def test_creation_outside_window_refused(self):
        with self.assertRaises(SaleRuleError):
            self._create(at(self.day, 14))
        self._create(at(self.day, 17))

    @ON
    def test_scheduled_sale_outside_windows_still_opens(self):
        sale = self._sale(start=timezone.now() - timedelta(minutes=1))
        MarketWindow.objects.create(start_time=time(0, 0), end_time=time(0, 1))  # ne contient pas la vente
        sale.open_sale()
        self.assertEqual(sale.status, FlashSaleStatus.LIVE)

    @ON
    def test_edit_title_of_old_sale_accepted_edit_time_refused(self):
        sale = self._sale(start=at(self.day, 14))
        update_flash_sale(
            sale=sale, seller=self.seller, title="Nouveau titre",
            start_time=sale.start_time, end_time=sale.end_time,
        )
        with self.assertRaises(SaleRuleError):
            update_flash_sale(
                sale=sale, seller=self.seller,
                start_time=at(self.day, 15), end_time=at(self.day, 16),
            )

    @ON
    def test_edit_view_title_only_and_time_change(self):
        sale = self._sale(start=at(self.day, 14))
        url = reverse("flash_sales:edit", args=[sale.pk])
        data = {
            "title": "Titre corrige",
            "start_time": timezone.localtime(sale.start_time).strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
        }
        self.client.post(url, data)
        sale.refresh_from_db()
        self.assertEqual(sale.title, "Titre corrige")
        self.client.post(url, {**data, "start_time": at(self.day, 15).strftime("%Y-%m-%dT%H:%M")})
        sale.refresh_from_db()
        self.assertEqual(sale.start_time, at(self.day, 14))

    @ON
    def test_vendor_form_refused_outside_window(self):
        data = {
            "title": "Vente",
            "start_time": at(self.day, 14).strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
        }
        resp = self.client.post(reverse("flash_sales:create"), data)
        self.assertContains(resp, "Le marché est ouvert de 9 h à 12 h")
        self.assertEqual(FlashSale.objects.count(), 0)

    @ON
    def test_team_assisted_entry_refused_outside_window(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        data = {
            "title": "Vente",
            "start_time": at(self.day, 14).strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
            "whatsapp_ref": "WhatsApp 22/10",
        }
        resp = self.client.post(reverse("assist:start", args=[self.seller.pk]), data)
        self.assertContains(resp, "Le marché est ouvert de 9 h à 12 h")
        self.assertEqual(FlashSale.objects.count(), 0)

    @ON
    def test_duplicate_button_moves_to_next_window(self):
        sale = self._sale(start=timezone.now() - timedelta(days=3), status=FlashSaleStatus.COMPLETED)
        clone = clone_flash_sale(sale=sale, seller=self.seller)
        self.assertTrue(fits_market(clone.start_time, clone.end_time))
        self.assertGreater(clone.start_time, timezone.now() + timedelta(hours=23))


@ON
class MarketAdminTests(AdminBase):
    def test_admin_add_refused_outside_window(self):
        start = at(_future_day(5), 14)
        resp = self.add(start=start)
        self.assertContains(resp, "Le marché est ouvert de 9 h à 12 h")
        self.assertEqual(FlashSale.objects.count(), 0)

    def test_admin_title_change_of_old_sale_accepted_time_change_refused(self):
        start = at(_future_day(5), 14)
        sale = self._existing(start)
        resp = self.change(sale, title="Corrigé")
        self.assertEqual(resp.status_code, 302)
        resp = self.change(sale, start_time_1="15:00:00", end_time_1="16:00:00")
        self.assertContains(resp, "Le marché est ouvert de 9 h à 12 h")

    def test_admin_windows_are_editable(self):
        resp = self.client.post(
            reverse("admin:flash_sales_marketwindow_add"),
            {"start_time": "13:00", "end_time": "15:00", "monday": "on", "is_active": "on"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(MarketWindow.objects.count(), 1)


class MarketMessageTests(SimpleTestCase):
    def test_hour_labels(self):
        from flash_sales.services.market_windows import hour_label

        self.assertEqual(hour_label(time(9)), "9 h")
        self.assertEqual(hour_label(time(0)), "00 h")
        self.assertEqual(hour_label(time(9, 30)), "9 h 30")


class OverlappingWindowTests(TestCase):
    def test_latest_closing_wins(self):
        MarketWindow.objects.create(start_time=time(9), end_time=time(12))
        MarketWindow.objects.create(start_time=time(11), end_time=time(14))
        start = at(_future_day(5), 11, 30)
        self.assertEqual(window_end(start), at(_future_day(5), 14))
        self.assertTrue(fits_market(start, start + timedelta(minutes=90)))


class ManualOpeningTests(RulesBase):
    def setUp(self):
        super().setUp()
        _set_plan(self.seller, Plan.PRO)
        self.day = _future_day(2)

    def _now(self, hour, minute=0):
        return patch("django.utils.timezone.now", return_value=at(self.day, hour, minute))

    @ON
    def test_early_opening_outside_window_refused(self):
        sale = self._sale(start=at(self.day, 17))
        with self._now(14), self.assertRaises(SaleOpeningRefused) as cm:
            sale.open_sale()
        self.assertEqual(str(cm.exception), MESSAGE)
        sale.refresh_from_db()
        self.assertEqual((sale.status, sale.start_time), (FlashSaleStatus.SCHEDULED, at(self.day, 17)))

    @ON
    def test_early_opening_inside_window_moves_the_sale(self):
        sale = self._sale(start=at(self.day, 17))
        with self._now(10):
            sale.open_sale()
        self.assertEqual((sale.status, sale.start_time), (FlashSaleStatus.LIVE, at(self.day, 10)))

    @ON
    def test_opening_at_the_planned_time_is_not_checked(self):
        sale = self._sale(start=at(self.day, 14))
        with self._now(14, 1):
            sale.open_sale()
        self.assertEqual((sale.status, sale.start_time), (FlashSaleStatus.LIVE, at(self.day, 14)))

    def test_early_opening_free_when_switch_off(self):
        sale = self._sale(start=at(self.day, 17))
        with self._now(14):
            sale.open_sale()
        self.assertEqual(sale.status, FlashSaleStatus.LIVE)

    @ON
    def test_refusal_is_shown_on_the_sale_page(self):
        sale = self._sale(start=at(self.day, 17))
        with self._now(14):
            resp = self.client.post(reverse("flash_sales:open", args=[sale.pk]), follow=True)
        self.assertRedirects(resp, reverse("flash_sales:detail", args=[sale.pk]))
        self.assertContains(resp, "Le marché est ouvert de 9 h à 12 h")
        sale.refresh_from_db()
        self.assertEqual(sale.status, FlashSaleStatus.SCHEDULED)
