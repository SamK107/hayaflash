"""F-191 : le numero de paiement reste visible sur l'accueil vendeur, avec son apercu cliente."""

from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from distrib.services.phones import display_phone
from distrib.tests_models import make_seller

CARD = 'data-testid="payment-phone-card"'
PREVIEW = 'data-testid="payment-phone-preview"'


@override_settings(CLIENT_CONFIRMATION_ENABLED=True)
class HomeCardTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.client.force_login(self.seller.user)

    def set_number(self) -> str:
        self.seller.payment_phone = "+22371112233"
        self.seller.save(update_fields=["payment_phone"])
        return display_phone("+22371112233")

    def home(self) -> str:
        return self.client.get(reverse("seller_home")).content.decode()

    def test_number_is_shown_with_a_link_to_change_it(self) -> None:
        number = self.set_number()
        html = self.home()
        self.assertIn(CARD, html)
        self.assertIn(number, html)
        self.assertIn(f'href="{reverse("seller_payment_phone")}"', html)
        self.assertIn("Modifier", html)

    def test_home_and_number_page_show_what_the_customer_reads(self) -> None:
        number = self.set_number()
        for html in (self.home(), self.client.get(reverse("seller_payment_phone")).content.decode()):
            self.assertIn(PREVIEW, html)
            self.assertIn(f"Paiement sur le numéro {number}", html)

    def test_without_a_number_only_the_invitation_is_shown(self) -> None:
        html = self.home()
        self.assertNotIn(CARD, html)
        self.assertIn('data-testid="payment-phone-banner"', html)

    def test_house_shop_has_neither(self) -> None:
        self.set_number()
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        self.assertNotIn(CARD, self.home())

    @override_settings(CLIENT_CONFIRMATION_ENABLED=False)
    def test_hidden_when_the_feature_is_off(self) -> None:
        self.set_number()
        self.assertNotIn(CARD, self.home())
