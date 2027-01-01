"""Œil « afficher le mot de passe » : chaque champ des quatre ecrans le demande."""

from __future__ import annotations

import re

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from distrib.tests_models import make_seller

PASSWORD_INPUT = re.compile(r'<input\b[^>]*type="password"[^>]*>')


@override_settings(CLIENT_CONFIRMATION_ENABLED=True)
class PasswordRevealTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def password_inputs(self, url_name: str) -> list[str]:
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200)
        return PASSWORD_INPUT.findall(response.content.decode())

    def assert_all_revealable(self, url_name: str, expected: int) -> list[str]:
        inputs = self.password_inputs(url_name)
        self.assertEqual(len(inputs), expected, inputs)
        for tag in inputs:
            self.assertIn("data-hf-password", tag)
        return inputs

    def log_in(self) -> None:
        self.client.force_login(make_seller("+22370000001").user)

    def test_login_page(self) -> None:
        self.assert_all_revealable("login", 1)

    def test_register_page(self) -> None:
        self.assert_all_revealable("register", 2)

    def test_settings_page(self) -> None:
        self.log_in()
        self.assert_all_revealable("seller_settings", 3)

    def test_payment_phone_page_keeps_its_autocomplete(self) -> None:
        self.log_in()
        (tag,) = self.assert_all_revealable("seller_payment_phone", 1)
        # F-239 : "current-password" ferait remplir le numero avec un identifiant.
        self.assertIn('autocomplete="new-password"', tag)
