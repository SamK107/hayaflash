"""Alerte « essai échu » du programme partenaires."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from partners.models import Partner
from partners.services import reporting
from partners.tests_models import make_partner

User = get_user_model()


class TrialExpiredAlertTests(TestCase):
    def setUp(self):
        cache.clear()
        self.partner = make_partner(code="ESS2026", name="Boubacar Essai", accept=False)

    def trial(self, *, ends_in_days, phase="trial", status="active"):
        today = timezone.localdate()
        Partner.objects.filter(pk=self.partner.pk).update(
            phase=phase,
            status=status,
            trial_start=today - timedelta(days=40),
            trial_end=today + timedelta(days=ends_in_days),
        )

    def codes(self):
        return [p.code for p in reporting.alerts()["trial_expired"]]

    def test_expired_trial_is_listed_and_counted(self):
        before = reporting.alerts()["total"]
        self.trial(ends_in_days=-1)
        self.assertEqual(self.codes(), ["ESS2026"])
        self.assertEqual(reporting.alerts()["total"], before + 1)

    def test_last_day_of_trial_is_not_expired(self):
        self.trial(ends_in_days=0)
        self.assertEqual(self.codes(), [])

    def test_contract_phase_never_alerts(self):
        self.trial(ends_in_days=-30, phase="contract")
        self.assertEqual(self.codes(), [])

    def test_paused_partner_is_ignored(self):
        self.trial(ends_in_days=-1, status="paused")
        self.assertEqual(self.codes(), [])

    def test_dashboard_shows_the_alert_with_a_link(self):
        self.trial(ends_in_days=-1)
        staff = User.objects.create_user(phone="+22379000021", password="x", display_name="E", is_staff=True)
        self.client.force_login(staff)
        page = self.client.get(reverse("partners_dashboard"))
        self.assertContains(page, "essai échu depuis le")
        self.assertContains(page, f'href="{reverse("partners_detail", args=[self.partner.pk])}">Ouvrir la fiche</a>')
