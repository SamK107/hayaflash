"""Alerte e-mail à l'équipe après une inscription publique."""

from __future__ import annotations

from unittest.mock import patch

from django.core import mail
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts.models import SellerProfile
from accounts.tests_signup_registration import PASSWORD, PHONE, SHOP, Base, payload
from config.settings._team_alerts import parse_email_list
from partners.tests_models import make_partner

TEAM = ["equipe@example.test", "fondateur@example.test"]


class ParseEmailListTests(SimpleTestCase):
    def test_comma_separated_and_trimmed(self):
        self.assertEqual(parse_email_list(" a@x.ml, ,b@x.ml "), ["a@x.ml", "b@x.ml"])

    def test_empty_disables(self):
        self.assertEqual(parse_email_list(""), [])


@override_settings(TEAM_ALERT_EMAILS=TEAM)
class TeamAlertTests(Base):
    def post(self, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("register"), payload(**extra))
        self.assertEqual(response.status_code, 302)
        return SellerProfile.objects.get(user__phone=PHONE)

    @override_settings(TEAM_ALERT_EMAILS=[])
    def test_disabled_when_the_list_is_empty(self):
        self.post()
        self.assertEqual(mail.outbox, [])

    def test_one_email_after_commit_without_personal_data(self):
        with self.captureOnCommitCallbacks() as callbacks:
            self.client.post(reverse("register"), payload())
        self.assertEqual(mail.outbox, [])  # rien avant le commit
        for callback in callbacks:
            callback()
        seller = SellerProfile.objects.get(user__phone=PHONE)
        (message,) = mail.outbox
        self.assertEqual(message.to, TEAM)
        self.assertEqual(message.subject, f"Nouvelle inscription HayaFlash : {SHOP}")
        for expected in (
            SHOP,
            seller.seller_code,
            "Inscription directe",
            f"http://testserver/platform-admin/boutiques/{seller.pk}/bilan/",
        ):
            self.assertIn(expected, message.body)
        self.assertNotIn("Partenaire :", message.body)
        for secret in ("70000061", PASSWORD):
            self.assertNotIn(secret, message.subject + message.body)

    def test_partner_is_named(self):
        make_partner(code="AWA2026", name="Awa Créatrice")
        self.post(partner_code="AWA2026")
        self.assertIn("Partenaire : Awa Créatrice", mail.outbox[0].body)
        self.assertIn("Code partenaire", mail.outbox[0].body)

    @override_settings(HAYAFLASH_PUBLIC_BASE_URL="https://hayaflash.example/")
    def test_configured_base_url_wins(self):
        seller = self.post()
        self.assertIn(f"https://hayaflash.example/platform-admin/boutiques/{seller.pk}/bilan/", mail.outbox[0].body)

    @override_settings(HAYAFLASH_PUBLIC_BASE_URL="", ALLOWED_HOSTS=["boutique.example"])
    def test_request_host_when_no_base_url(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("register"), payload(), HTTP_HOST="boutique.example")
        self.assertIn("http://boutique.example/platform-admin/boutiques/", mail.outbox[0].body)

    def test_newline_in_shop_name_still_sends(self):
        self.post(business_name="Boutique\nAwa")
        self.assertEqual(mail.outbox[0].subject, f"Nouvelle inscription HayaFlash : {SHOP}")

    def test_refused_registration_sends_nothing(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("register"), payload(accept_terms=""))
        self.assertEqual(mail.outbox, [])

    def test_smtp_failure_never_breaks_registration(self):
        with patch("accounts.tasks.send_mail", side_effect=OSError(f"550 {PHONE} equipe@example.test")):
            with self.assertLogs("accounts.tasks", level="ERROR") as logs:
                self.post()
        output = "\n".join(logs.output)
        self.assertIn("OSError", output)
        for secret in ("70000061", "example.test", SHOP):
            self.assertNotIn(secret, output)

    def test_broker_failure_never_breaks_registration(self):
        with patch("accounts.tasks.notify_team_new_signup.apply_async", side_effect=ConnectionError("redis")):
            with self.assertLogs("accounts.services.signup", level="ERROR"):
                self.post()
        self.assertEqual(mail.outbox, [])

    def test_scheduling_failure_never_breaks_registration(self):
        with patch("accounts.services.signup.absolute_url", side_effect=RuntimeError("boom")):
            with self.assertLogs("accounts.services.signup", level="ERROR"):
                self.post()
