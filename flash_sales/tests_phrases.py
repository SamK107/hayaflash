"""Phrases de titre de la vente assistee (spec lot B § 4.1 et § 6.2)."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from core.choices import SaleCategory
from flash_sales.services.phrases import (
    MOMENTS,
    moment_for,
    proposal_index,
    title_proposals,
)

CATEGORIES = [c.value for c in SaleCategory]
TODAY = datetime(2026, 12, 21).date()  # un lundi
NOW = timezone.make_aware(datetime(2026, 12, 21, 7, 0))


def _every_case():
    """(categorie, moment, jour, aujourd'hui)"""
    for category in CATEGORIES:
        for moment in MOMENTS:
            yield category, moment, TODAY, True
            for offset in range(7):
                yield category, moment, TODAY + timedelta(days=offset), False


class TitleProposalTests(SimpleTestCase):
    def test_three_distinct_short_titles_for_every_case(self):
        for category, moment, day, today in _every_case():
            titles = title_proposals(category, moment, day, today=today)
            with self.subTest(category=category, moment=moment, day=day, today=today):
                self.assertEqual(len(set(titles)), 3)
                for title in titles:
                    self.assertLessEqual(len(title), 32, title)

    def test_literal_sentences(self):
        tuesday = TODAY + timedelta(days=1)
        cases = [
            (("mode", "soir", TODAY, True), ["La mode de ce soir", "Mode : vente ce soir", "Ce soir : la mode"]),
            (("mode", "soir", tuesday, False), ["La mode de mardi soir", "Mode : vente de mardi", "Mardi soir : la mode"]),
            (("mode", "matin", TODAY, True), ["La mode de ce matin", "Mode : vente ce matin", "Ce matin : la mode"]),
            (("mode", "matin", tuesday, False), ["La mode de mardi matin", "Mode : vente de mardi", "Mardi matin : la mode"]),
            (("mode", "journee", TODAY, True), ["La mode d'aujourd'hui", "Mode : vente aujourd'hui", "Aujourd'hui : la mode"]),
            (("mode", "journee", tuesday, False), ["La mode de mardi", "Mode : vente de mardi", "Mardi : la mode"]),
            (("mode", "autre", TODAY, False), ["La mode en vente", "Notre vente mode", "À vendre : la mode"]),
            (
                ("maison", "soir", TODAY, True),
                ["La déco maison de ce soir", "Déco maison : vente ce soir", "Ce soir : la déco maison"],
            ),
            (
                ("electronique", "autre", TODAY, False),
                ["Les appareils en vente", "Notre vente appareils", "À vendre : les appareils"],
            ),
        ]
        for (category, moment, day, today), expected in cases:
            with self.subTest(category=category, moment=moment, today=today):
                self.assertEqual(title_proposals(category, moment, day, today=today), expected)

    def test_unknown_or_blank_category_uses_autre(self):
        expected = title_proposals("autre", "soir", TODAY, today=True)
        self.assertEqual(expected[0], "Les articles de ce soir")
        self.assertEqual(title_proposals("", "soir", TODAY, today=True), expected)
        self.assertEqual(title_proposals("sacs", "soir", TODAY, today=True), expected)

    def test_moment_follows_the_start_hour(self):
        for hour, minute, expected in [(9, 0, "matin"), (11, 59, "matin"), (12, 0, "journee"),
                                       (16, 59, "journee"), (17, 0, "soir"), (23, 0, "soir"),
                                       (4, 59, "soir"), (5, 0, "matin")]:
            start = timezone.make_aware(datetime(2026, 12, 21, hour, minute))
            with self.subTest(hour=hour, minute=minute):
                self.assertEqual(moment_for(start), expected)

    def test_other_days_never_say_demain_or_ce(self):
        for category, moment, day, today in _every_case():
            if today:
                continue
            for title in title_proposals(category, moment, day, today=False):
                lowered = title.lower()
                self.assertNotIn("demain", lowered)
                self.assertNotIn("ce soir", lowered)
                self.assertNotIn("ce matin", lowered)
                self.assertNotIn("aujourd", lowered)

    def test_no_invented_promise(self):
        for category, moment, day, today in _every_case():
            for title in title_proposals(category, moment, day, today=today):
                for word in ("promo", "stock", "nouveau", "nouveauté", "arrivage"):
                    self.assertNotIn(word, title.lower())

    def test_every_proposal_is_recognised(self):
        for category, moment, day, today in _every_case():
            for index, title in enumerate(title_proposals(category, moment, day, today=today)):
                self.assertEqual(proposal_index(title), index, title)
        self.assertIsNone(proposal_index("Mes robes"))
        self.assertIsNone(proposal_index(""))
