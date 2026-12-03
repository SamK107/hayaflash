"""C14 : message distinct pour un compte inactif, uniquement quand le mot de passe est correct."""

from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()

PHONE = "+22370006600"
PASSWORD = "x-Bon-Mot-2026"
INACTIVE = "Votre compte n&#x27;est pas encore actif. Contactez le support HayaFlash sur WhatsApp depuis votre numéro inscrit."
GENERIC = "Numéro de téléphone ou mot de passe incorrect."


class InactiveLoginTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(phone=PHONE, password=PASSWORD, display_name="Vendeuse", is_active=False)

    def post(self, phone=PHONE, password=PASSWORD):
        return self.client.post(reverse("login"), {"phone": phone, "password": password})

    def assert_generic(self, response):
        self.assertContains(response, GENERIC)
        self.assertNotContains(response, "pas encore actif")

    def test_good_password_inactive_account(self):
        response = self.post()
        self.assertContains(response, INACTIVE)
        self.assertNotContains(response, GENERIC)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_wrong_password_inactive_account(self):
        self.assert_generic(self.post(password="x-Faux-2026"))

    def test_unknown_number(self):
        self.assert_generic(self.post(phone="+22370006699"))

    def test_wrong_password_active_account(self):
        User.objects.filter(pk=self.user.pk).update(is_active=True)
        self.assert_generic(self.post(password="x-Faux-2026"))

    def test_no_extra_password_hashing(self):
        """Meme travail qu'un compte actif au mot de passe faux : rien a deduire du temps de reponse."""
        def count(password):
            original = User.check_password
            with mock.patch.object(User, "check_password", autospec=True, side_effect=original) as spy:
                self.post(password=password)
            return spy.call_count

        inactive = (count("x-Faux-2026"), count(PASSWORD))
        User.objects.filter(pk=self.user.pk).update(is_active=True)
        self.assertEqual(inactive[0], count("x-Faux-2026"))
        self.assertLessEqual(inactive[1], inactive[0])

    def test_unverified_number_still_logs_in(self):
        User.objects.filter(pk=self.user.pk).update(is_active=True, is_phone_verified=False)
        self.assertEqual(self.post().status_code, 302)
