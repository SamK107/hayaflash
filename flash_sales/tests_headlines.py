"""Accroches de vente : liste, conditions et rotation (docs/specs/LOT_F_SPEC.md)."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.models import HeadlineCondition, SaleHeadline
from flash_sales.services.headlines import (
    HeadlineContext,
    all_headlines,
    default_headline,
    headline_choices,
    headlines_enabled,
    is_true,
    step_headline,
)

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True)

# Lundi 4 janvier 2027.
MONDAY = datetime(2027, 1, 4)


def _at(hour, *, day=0, minute=0):
    return timezone.make_aware(MONDAY + timedelta(days=day, hours=hour, minutes=minute))


def _ctx(category="mode", start=None, **facts):
    return HeadlineContext(category=category, start=start, **facts)


def _h(text):
    return SaleHeadline.objects.get(text=text)


def _texts(category="mode", **kwargs):
    return headline_choices(all_headlines(), _ctx(category, **kwargs))


class FlagTests(TestCase):
    def test_off_by_default(self):
        self.assertFalse(headlines_enabled())

    def test_needs_the_assisted_sale(self):
        with override_settings(HAYAFLASH_HEADLINES=True, HAYAFLASH_ASSISTED_SALE=False):
            self.assertFalse(headlines_enabled())
        with ON:
            self.assertTrue(headlines_enabled())


class SeedTests(TestCase):
    def test_starting_list(self):
        self.assertEqual(SaleHeadline.objects.count(), 85)
        self.assertTrue(all(len(h.text) <= 32 for h in SaleHeadline.objects.all()))
        self.assertEqual(_h("La vente du soir").condition, HeadlineCondition.TONIGHT)
        self.assertEqual(_h("Les bonnes affaires du matin").condition, HeadlineCondition.MORNING)
        self.assertEqual(_h("Spécial week-end").condition, HeadlineCondition.WEEKEND)
        self.assertEqual(_h("Prix en baisse").condition, HeadlineCondition.STRUCK_PRICE)
        self.assertEqual(_h("Déstockage").condition, HeadlineCondition.MANUAL)
        self.assertEqual(_h("Trouve ta paire").categories, ["chaussures"])
        self.assertEqual(_h("À ne pas rater").categories, [])

    def test_headlines_addressed_to_a_woman(self):
        women = SaleHeadline.objects.filter(for_women=True)
        self.assertEqual(
            {h.text: h.categories for h in women},
            {
                "Habille-toi comme une reine": ["mode"],
                "Prête pour la fête": ["mode", "chaussures", "beaute"],
                "Sois la plus élégante": ["mode"],
                "Brille jusqu'aux pieds": ["chaussures"],
                "Reine de la soirée": ["beaute"],
                "Belle au naturel": ["beaute"],
            },
        )

    def test_every_type_has_at_least_ten_of_its_own(self):
        for category in ("mode", "chaussures", "beaute", "electronique", "alimentation", "maison"):
            own = [h for h in SaleHeadline.objects.all() if category in h.categories]
            self.assertGreaterEqual(len(own), 10, category)

    def test_feasts_wait_for_their_dates(self):
        dated = set(
            SaleHeadline.objects.filter(condition=HeadlineCondition.DATES).values_list("text", flat=True)
        )
        self.assertEqual(
            dated,
            {"Jour de fête", "Spécial Tabaski", "Spécial Ramadan", "Spécial Korité",
             "Spécial Maouloud", "Spécial fin d'année", "C'est la rentrée"},
        )
        self.assertFalse(SaleHeadline.objects.filter(date_from__isnull=False).exists())

    def test_longer_than_32_is_refused(self):
        with self.assertRaises(ValidationError):
            SaleHeadline(text="x" * 33).full_clean()


class ConditionTests(TestCase):
    def assertTruth(self, text, expected, **kwargs):
        self.assertEqual(is_true(_h(text), _ctx(**kwargs)), expected, kwargs)

    def test_tonight_uses_the_sale_hour_whatever_the_day(self):
        text = "La vente du soir"
        self.assertTruth(text, True, start=_at(17))
        self.assertTruth(text, True, start=_at(20))
        self.assertTruth(text, False, start=_at(16, minute=59))
        self.assertTruth(text, True, start=_at(20, day=1))  # demain soir
        self.assertTruth(text, True, start=_at(18, day=4))  # vendredi
        # De 0 h a 4 h 59 : le soir de la veille.
        self.assertTruth(text, True, start=_at(1, day=1))
        self.assertTruth(text, True, start=_at(4, day=1, minute=59))
        self.assertTruth(text, False, start=_at(5, day=1))
        self.assertTruth(text, False, start=None)
        self.assertEqual(HeadlineCondition.TONIGHT.label, "Soir")

    def test_morning(self):
        text = "Les bonnes affaires du matin"
        self.assertTruth(text, True, start=_at(5, day=2))
        self.assertTruth(text, True, start=_at(11, minute=59))
        self.assertTruth(text, False, start=_at(12))
        self.assertTruth(text, False, start=_at(4))
        self.assertTruth(text, False, start=None)

    def test_weekend_uses_the_sale_day(self):
        text = "Spécial week-end"
        self.assertTruth(text, True, start=_at(9, day=5))  # samedi
        self.assertTruth(text, True, start=_at(20, day=6))  # dimanche
        self.assertTruth(text, True, start=_at(1, day=7))  # nuit de dimanche a lundi
        self.assertTruth(text, False, start=_at(1, day=5))  # nuit de vendredi a samedi
        self.assertTruth(text, False, start=_at(9, day=4))
        self.assertTruth(text, False, start=None)

    def test_struck_price(self):
        self.assertTruth("Prix en baisse", False, start=_at(9))
        self.assertTruth("Prix en baisse", True, start=_at(9), struck_price=True)

    def test_women_headlines(self):
        text = "Habille-toi comme une reine"
        self.assertTruth(text, True, category="mode")
        self.assertTruth(text, False, category="chaussures")
        self.assertTruth(text, False, category="autre")
        self.assertTruth(text, False, category="")
        self.assertTruth(text, False, category="mode", for_man=True)

    def test_women_headline_without_types_still_needs_a_known_type(self):
        h = SaleHeadline.objects.create(text="Pour toi madame", for_women=True)
        self.assertTrue(is_true(h, _ctx("maison")))
        self.assertFalse(is_true(h, _ctx("autre")))
        self.assertFalse(is_true(h, _ctx("")))

    def test_type_restriction(self):
        self.assertTruth("Trouve ta paire", True, category="chaussures")
        self.assertTruth("Trouve ta paire", False, category="mode")


class ChoiceTests(TestCase):
    def test_default_first_and_only_true_ones(self):
        texts = _texts("chaussures")
        self.assertEqual(texts[0], "À ne pas rater")
        self.assertIn("Trouve ta paire", texts)
        self.assertIn("Déstockage", texts)
        self.assertNotIn("Habille-toi comme une reine", texts)
        self.assertNotIn("La vente du soir", texts)

    def test_next_after_the_last_used(self):
        entries = all_headlines()
        ctx = _ctx()
        self.assertEqual(default_headline(entries, ctx, after="À ne pas rater"), "Choisis pour toi")
        # Les « au choix » ne sont jamais proposees d'office.
        self.assertEqual(
            default_headline(entries, ctx, after="Fais-toi plaisir"), "Habille-toi comme une reine"
        )
        last = entries[-1].text
        self.assertEqual(default_headline(entries, ctx, after=last), "À ne pas rater")

    def test_after_a_headline_that_is_no_longer_true(self):
        self.assertEqual(
            default_headline(all_headlines(), _ctx(), after="La vente du soir"),
            "Habille-toi comme une reine",
        )

    def test_never_twice_in_a_row(self):
        entries = all_headlines()
        previous = None
        for _ in range(30):
            chosen = default_headline(entries, _ctx(), after=previous)
            self.assertNotEqual(chosen, previous)
            previous = chosen

    def test_inactive_and_reordered(self):
        SaleHeadline.objects.filter(text="À ne pas rater").update(is_active=False)
        SaleHeadline.objects.filter(text="Fais-toi plaisir").update(position=0)
        self.assertEqual(_texts()[0], "Fais-toi plaisir")
        self.assertNotIn("À ne pas rater", _texts())

    def test_empty_list(self):
        SaleHeadline.objects.all().delete()
        self.assertEqual(_texts(), [])
        self.assertIsNone(default_headline(all_headlines(), _ctx()))

    def test_arrows(self):
        entries, ctx = all_headlines(), _ctx()
        self.assertEqual(step_headline(entries, ctx, "À ne pas rater", 1), "Choisis pour toi")
        self.assertEqual(step_headline(entries, ctx, "Choisis pour toi", -1), "À ne pas rater")
        # Titre ecrit a la main : premiere ou derniere de la liste.
        self.assertEqual(step_headline(entries, ctx, "Mes sacs", 1), "À ne pas rater")
        self.assertEqual(
            step_headline(entries, ctx, "Mes sacs", -1), step_headline(entries, ctx, "À ne pas rater", -1)
        )


class AdminTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        admin = get_user_model().objects.create_superuser(phone="+22370000099", password="pw-admin-123")
        self.client.force_login(admin)

    def test_list_is_editable_and_escaped(self):
        SaleHeadline.objects.create(text="<b>gras</b>", position=999)
        response = self.client.get(reverse("admin:flash_sales_saleheadline_changelist"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for field in ("text", "condition", "for_women", "for_mode", "position", "is_active"):
            self.assertIn(f'name="form-0-{field}"', html)
        self.assertNotIn("<b>gras</b>", html)

    def test_add(self):
        url = reverse("admin:flash_sales_saleheadline_add")
        response = self.client.post(
            url,
            {"text": "  Rentrée des classes  ", "condition": "always", "position": "5", "is_active": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SaleHeadline.objects.filter(text="Rentrée des classes").exists())


class FridayAndDatesTests(TestCase):
    def assertTruth(self, headline, expected, start):
        self.assertEqual(is_true(headline, _ctx(start=start)), expected, start)

    def test_friday_follows_the_day_of_the_sale(self):
        headline = _h("Ta tenue du vendredi")
        self.assertEqual(headline.condition, HeadlineCondition.FRIDAY)
        self.assertTruth(headline, True, _at(10, day=4))     # vendredi
        self.assertTruth(headline, True, _at(1, day=5))      # nuit de vendredi a samedi
        self.assertTruth(headline, False, _at(10, day=3))    # jeudi
        self.assertTruth(headline, False, None)

    def test_without_both_dates_a_feast_is_never_proposed(self):
        headline = _h("Spécial Tabaski")
        self.assertTruth(headline, False, _at(10))
        headline.date_from = _at(0).date()
        self.assertTruth(headline, False, _at(10))

    def test_a_feast_is_proposed_between_its_dates_included(self):
        headline = _h("Spécial Tabaski")
        headline.date_from, headline.date_to = _at(0, day=1).date(), _at(0, day=3).date()
        for day, expected in ((0, False), (1, True), (3, True), (4, False)):
            self.assertTruth(headline, expected, _at(10, day=day))
        self.assertTruth(headline, False, None)

    def test_dates_in_the_wrong_order_are_refused(self):
        headline = _h("Spécial Tabaski")
        headline.date_from, headline.date_to = _at(0, day=3).date(), _at(0).date()
        with self.assertRaises(ValidationError):
            headline.full_clean()
