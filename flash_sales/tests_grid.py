"""Grille des plages du marche : heure proposee, jours, marche libre (spec lot B § 7.8)."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.models import MarketSettings, MarketWindow
from flash_sales.services.assisted import upcoming_slots
from flash_sales.services.market_windows import (
    check_market_window,
    fits_market,
    market_windows_enabled,
    window_end,
)
from flash_sales.services.rules import SaleRuleError
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_rules import RulesBase

NOW = timezone.make_aware(datetime(2026, 12, 21, 10, 0))  # lundi 10 h
MARKET_ON = override_settings(HAYAFLASH_MARKET_WINDOWS_ENABLED=True)


def at(day_offset, hour, minute=0):
    day = NOW + timedelta(days=day_offset)
    return day.replace(hour=hour, minute=minute)


def _labels(now):
    return [label for _, label, _ in upcoming_slots(now)]


def _window(start, end, **kw):
    return MarketWindow.objects.create(start_time=time(start), end_time=time(end), **kw)


class ProposedHourSlotTests(RulesBase):
    def test_default_buttons(self):
        self.assertEqual(
            upcoming_slots(NOW),
            [
                ("2026-12-21T20:00", "Ce soir 20 h", at(0, 20)),
                ("2026-12-22T09:00", "Demain 9 h", at(1, 9)),
                ("2026-12-22T20:00", "Demain 20 h", at(1, 20)),
            ],
        )

    def test_ce_soir_is_hidden_from_20_h(self):
        for now in (at(0, 20), at(0, 21, 30)):
            self.assertEqual(_labels(now), ["Demain 9 h", "Demain 20 h", "Mercredi 9 h"])
        self.assertEqual(_labels(at(0, 19, 59))[0], "Ce soir 20 h")

    def test_morning_of_the_same_day(self):
        self.assertEqual(_labels(at(0, 7))[0], "Aujourd'hui 9 h")

    def test_night_slot_belongs_to_the_evening_before(self):
        _window(0, 3, proposed_time=time(1))
        self.assertEqual(_labels(at(0, 23))[:2], ["Ce soir 1 h", "Demain soir 1 h"])

    def test_proposed_hour_of_the_grid(self):
        _window(18, 23, proposed_time=time(21, 30))
        self.assertEqual(_labels(NOW)[0], "Ce soir 21 h 30")

    def test_empty_proposed_hour_means_opening(self):
        _window(18, 23)
        self.assertEqual(_labels(NOW)[0], "Ce soir 18 h")

    def test_proposed_hour_outside_its_window_is_hidden(self):
        _window(9, 12, proposed_time=time(15))
        _window(17, 0, proposed_time=time(19))
        self.assertEqual(_labels(NOW), ["Ce soir 19 h", "Demain 19 h", "Mercredi 19 h"])

    def test_unchecked_day_has_no_button(self):
        _window(17, 0, proposed_time=time(20), monday=False, tuesday=False)
        self.assertEqual(_labels(NOW), ["Mercredi 20 h", "Jeudi 20 h", "Vendredi 20 h"])

    def test_a_single_weekly_day_still_gives_three_buttons(self):
        days = dict.fromkeys(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday"), False
        )
        _window(17, 0, proposed_time=time(20), **days)
        self.assertEqual([start for _, _, start in upcoming_slots(NOW)], [at(6, 20), at(13, 20), at(20, 20)])


class DaysRuleTests(RulesBase):
    def test_window_applies_on_its_days_only(self):
        _window(9, 12, monday=False)
        self.assertFalse(fits_market(at(0, 9), at(0, 10)))  # lundi
        self.assertTrue(fits_market(at(1, 9), at(1, 10)))  # mardi
        self.assertIsNone(window_end(at(0, 9)))

    def test_row_without_any_day_counts_as_inactive(self):
        days = dict.fromkeys(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), False
        )
        _window(13, 15, **days)
        self.assertTrue(fits_market(at(0, 9), at(0, 10)))  # valeurs de depart

    @MARKET_ON
    def test_message_lists_the_hours_of_that_day(self):
        _window(9, 12)
        _window(17, 0, monday=False)
        with self.assertRaises(SaleRuleError) as cm:
            check_market_window(at(0, 17), at(0, 18))
        self.assertEqual(
            cm.exception.messages,
            ["Le marché est ouvert de 9 h à 12 h. La vente doit tenir dans une de ces plages."],
        )

    @MARKET_ON
    def test_closed_day_message(self):
        _window(9, 12, monday=False)
        with self.assertRaises(SaleRuleError) as cm:
            check_market_window(at(0, 9), at(0, 10))
        self.assertEqual(cm.exception.messages, ["Le marché est fermé ce jour-là. Choisis un autre jour."])

    def test_clean_rules(self):
        def build(**kw):
            values = {"start_time": time(17), "end_time": time(0), **kw}
            MarketWindow(**values).full_clean()

        build(proposed_time=time(20))
        build(proposed_time=time(17))
        build()  # vide = ouverture
        for wrong in (time(16, 59), time(9)):
            with self.assertRaises(ValidationError):
                build(proposed_time=wrong)
        with self.assertRaises(ValidationError):
            build(start_time=time(9), end_time=time(12), proposed_time=time(12))
        with self.assertRaises(ValidationError):
            build(**dict.fromkeys(
                ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), False
            ))


class FreeMarketTests(RulesBase):
    def test_free_market_lifts_the_rule(self):
        with MARKET_ON:
            self.assertTrue(market_windows_enabled())
            MarketSettings.objects.create(free_market=True)
            self.assertFalse(market_windows_enabled())
            check_market_window(at(0, 3), at(0, 4))
            self.assertEqual(_labels(NOW)[0], "Ce soir 20 h")  # le rendez-vous reste propose

    def test_switch_off_reads_nothing(self):
        with self.assertNumQueries(0):
            self.assertFalse(market_windows_enabled())


class GridAdminTests(AdminBase):
    url = property(lambda self: reverse("admin:flash_sales_marketwindow_changelist"))

    def test_empty_table_shows_the_two_default_rows(self):
        self.assertEqual(MarketWindow.objects.count(), 0)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        rows = list(MarketWindow.objects.values_list("start_time", "end_time", "proposed_time", "is_active"))
        self.assertEqual(
            rows,
            [(time(9), time(12), time(9), True), (time(17), time(0), time(20), True)],
        )
        window = MarketWindow.objects.first()
        self.assertTrue(all(getattr(window, day) for day in MarketWindow.DAY_FIELDS))
        self.client.get(self.url)
        self.assertEqual(MarketWindow.objects.count(), 2)

    def test_existing_grid_is_not_completed(self):
        _window(13, 15)
        self.client.get(self.url)
        self.assertEqual(MarketWindow.objects.count(), 1)

    def test_grid_is_editable_in_the_list(self):
        self.client.get(self.url)
        first, second = MarketWindow.objects.all()
        data = {
            "form-TOTAL_FORMS": "2",
            "form-INITIAL_FORMS": "2",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "1000",
            "_save": "Enregistrer",
        }
        for index, row in enumerate((first, second)):
            data.update(
                {
                    f"form-{index}-id": str(row.pk),
                    f"form-{index}-start_time": row.start_time.strftime("%H:%M"),
                    f"form-{index}-end_time": row.end_time.strftime("%H:%M"),
                    f"form-{index}-proposed_time": "10:00" if index == 0 else "21:00",
                    f"form-{index}-monday": "on",
                    f"form-{index}-is_active": "on",
                }
            )
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        first.refresh_from_db()
        self.assertEqual((first.proposed_time, first.monday, first.tuesday), (time(10), True, False))

    def test_free_market_checkbox(self):
        url = reverse("admin:flash_sales_marketsettings_changelist")
        resp = self.client.get(url)
        self.assertContains(resp, "Marché libre 24 h/24")
        row = MarketSettings.objects.get()
        self.assertFalse(row.free_market)
        resp = self.client.post(
            url,
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "1",
                "form-MIN_NUM_FORMS": "0",
                "form-MAX_NUM_FORMS": "1000",
                "form-0-id": str(row.pk),
                "form-0-free_market": "on",
                "_save": "Enregistrer",
            },
        )
        self.assertEqual(resp.status_code, 302)
        row.refresh_from_db()
        self.assertTrue(row.free_market)
        resp = self.client.get(reverse("admin:flash_sales_marketsettings_add"))
        self.assertEqual(resp.status_code, 403)

    def test_changing_the_grid_never_moves_a_scheduled_sale(self):
        start = at(30, 9)
        sale = self._existing(start)
        _window(13, 15, proposed_time=time(14))
        MarketSettings.objects.create(free_market=True)
        sale.refresh_from_db()
        self.assertEqual((sale.start_time, sale.end_time), (start, start + timedelta(hours=1)))
