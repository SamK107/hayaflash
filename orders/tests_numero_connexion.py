"""Decision du 06/12 : le numero de connexion n'est jamais affiche ni enregistre sur la
commande. Sans numero de paiement, message neutre ; avec un numero de paiement, ce numero."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from distrib.tests_models import make_seller
from orders.services.client_confirmation import send_request_url
from orders.testing_confirmation import make_sale, place_order

ON = override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False)
LOGIN_PHONE = "+22370000001"
LOGIN_FORMS = ("70000001", "70 00 00 01", "+22370000001")
NEUTRAL = "La boutique te contactera pour le paiement"


def message_text(order) -> str:
    url = send_request_url(order, lambda path: f"http://testserver{path}")
    return parse_qs(urlsplit(url).query)["text"][0]


@ON
class LoginPhoneNeverShownTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller(LOGIN_PHONE)
        self.sale, self.product = make_sale(self.seller)
        self.client = Client()

    def _page(self, order) -> str:
        return self.client.get(reverse("order_confirmation", args=[order.client_confirmation_token])).content.decode()

    def test_without_payment_phone_nothing_is_stored_and_the_text_is_neutral(self) -> None:
        order = place_order(self.sale, self.product)
        self.assertEqual(order.payment_phone_snapshot, "")
        page, text = self._page(order), message_text(order)
        self.assertIn(NEUTRAL, page)
        self.assertIn(NEUTRAL, text)
        for form in LOGIN_FORMS:
            self.assertNotIn(form, page)
            self.assertNotIn(form, text)

    def test_with_payment_phone_only_that_number_is_shown(self) -> None:
        self.seller.payment_phone = "+22376123456"
        self.seller.save()
        order = place_order(self.sale, self.product)
        self.assertEqual(order.payment_phone_snapshot, "+22376123456")
        page, text = self._page(order), message_text(order)
        self.assertIn("+223 76 12 34 56", page)
        self.assertIn("+223 76 12 34 56", text)
        self.assertNotIn(NEUTRAL, text)
        for form in LOGIN_FORMS:
            self.assertNotIn(form, page)
            self.assertNotIn(form, text)


@ON
class PaymentPhoneBannerTests(TestCase):
    TEXT = "Ajoute le numéro où tes clientes te paient"

    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller(LOGIN_PHONE)
        self.client = Client()
        self.client.force_login(self.seller.user)

    def _home(self) -> str:
        cache.clear()
        return self.client.get(reverse("seller_home")).content.decode()

    def test_shown_when_payment_phone_is_empty_with_link_to_the_field(self) -> None:
        body = self._home()
        self.assertIn(self.TEXT, body)
        self.assertIn(reverse("seller_payment_phone"), body)

    def test_hidden_when_payment_phone_is_filled(self) -> None:
        self.seller.payment_phone = "+22376123456"
        self.seller.save()
        self.assertNotIn(self.TEXT, self._home())

    def test_hidden_for_a_house_shop(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save()
        self.assertNotIn(self.TEXT, self._home())

    @override_settings(CLIENT_CONFIRMATION_ENABLED=False)
    def test_hidden_when_the_feature_is_off(self) -> None:
        self.assertNotIn(self.TEXT, self._home())
