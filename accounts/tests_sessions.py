"""F-194 : « Déconnexion de tous les appareils » et changement de mot de passe."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from accounts.services.suspension import suspend_shop
from distrib.tests_models import make_seller

User = get_user_model()


class OtherSessionsTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.user = self.seller.user
        self.user.set_password("Ancien-passe-123")
        self.user.save(update_fields=["password"])
        self.here, self.there = Client(), Client()
        self.here.force_login(self.user)
        self.there.force_login(self.user)
        self.stranger = make_seller("+22370000002")
        self.other_account = Client()
        self.other_account.force_login(self.stranger.user)
        self.url = reverse("seller_settings")

    def connected(self, client: Client) -> bool:
        return client.get(self.url).status_code == 200

    def assert_only_here_stays(self) -> None:
        self.assertTrue(self.connected(self.here), "l'appareil courant doit rester connecte")
        self.assertFalse(self.connected(self.there), "l'autre appareil doit etre deconnecte")
        self.assertTrue(self.connected(self.other_account), "un autre compte ne doit pas bouger")

    def test_logout_everywhere_closes_every_other_session(self) -> None:
        response = self.here.post(self.url, {"action": "logout_others"})
        self.assertRedirects(response, self.url)
        self.assert_only_here_stays()

    def test_password_change_closes_every_other_session(self) -> None:
        self.here.post(
            self.url,
            {
                "action": "change_password",
                "current_password": "Ancien-passe-123",
                "new_password": "Nouveau-passe-456",
                "confirm_password": "Nouveau-passe-456",
            },
        )
        self.assert_only_here_stays()

    def test_get_does_not_log_anything_out(self) -> None:
        self.here.get(self.url + "?action=logout_others")
        self.assertTrue(self.connected(self.there))

    def test_suspended_shop_can_still_close_its_sessions(self) -> None:
        suspend_shop(self.seller, actor=None, reason="test")
        self.here.post(self.url, {"action": "logout_others"})
        self.assertFalse(self.connected(self.there))

    def test_settings_page_posts_to_the_new_action(self) -> None:
        html = self.here.get(self.url).content.decode()
        self.assertIn('name="action" value="logout_others"', html)
        self.assertIn("Tu restes connecté sur cet appareil", html)
