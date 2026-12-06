"""SPEC_06 F1.3 (points 2 et 4) : envoi du lien, badges et filtre « À relancer »."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from distrib.tests_models import make_seller
from notifications.services.whatsapp import international_digits
from orders.models import Order
from orders.services.client_confirmation import confirm_by_client, decline_by_client, expire_client_confirmations
from orders.testing_confirmation import make_distrib_product, make_sale, place_order

ON = override_settings(CLIENT_CONFIRMATION_ENABLED=True)
SEND = "Envoyer la demande de confirmation"


def message_of(body: str) -> tuple[str, str]:
    """(numero destinataire, texte) du premier lien wa.me de la page."""
    link = body.split('href="https://wa.me/')[1].split('"')[0].replace("&amp;", "&")
    parts = urlsplit(f"https://wa.me/{link}")
    return parts.path.lstrip("/"), parse_qs(parts.query)["text"][0]


class DashboardBase(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.sale, self.product = make_sale(self.seller)
        self.client = Client()
        self.client.force_login(self.seller.user)

    def page(self, query="") -> str:
        cache.clear()
        return self.client.get(reverse("orders:seller_dashboard") + query).content.decode()

    def fragment(self, query="") -> str:
        cache.clear()
        return self.client.get(reverse("orders:seller_dashboard_orders") + query).content.decode()


@ON
class SellerDashboardTests(DashboardBase):
    def test_send_button_builds_a_whatsapp_message_with_the_link(self) -> None:
        order = place_order(self.sale, self.product, phone="66 55 44 33")
        body = self.page()
        self.assertIn(SEND, body)
        recipient, text = message_of(body)
        self.assertEqual(recipient, "22366554433")
        self.assertIn(f"http://testserver/c/{order.client_confirmation_token}/", text)
        self.assertIn("Sac wax", text)
        self.assertIn("La boutique te contactera pour le paiement", text)
        self.assertNotIn("70 00 00 01", text)

    def test_badges_follow_the_client_answer(self) -> None:
        order = place_order(self.sale, self.product)
        self.assertIn("En attente", self.page())
        confirm_by_client(order.pk)
        body = self.page()
        self.assertIn("Confirmée par la cliente", body)
        self.assertNotIn(SEND, body)
        other = place_order(self.sale, self.product)
        decline_by_client(other.pk)
        self.assertIn("Annulée par la cliente", self.page())

    def test_expired_badge(self) -> None:
        order = place_order(self.sale, self.product)
        expire_client_confirmations(now=order.client_confirmation_deadline)
        Order.service_objects.filter(pk=order.pk).update(
            client_confirmation_deadline=order.created_at
        )
        expire_client_confirmations()
        self.assertIn("Délai dépassé", self.fragment())

    def test_follow_up_filter_is_kept_by_the_refresh(self) -> None:
        done = place_order(self.sale, self.product, phone="+22366000001")
        waiting = place_order(self.sale, self.product, phone="+22366000002")
        confirm_by_client(done.pk)
        self.assertIn("À relancer (1)", self.page())
        body = self.page("?relance=1")
        self.assertIn(f"order-row-{waiting.pk}", body)
        self.assertNotIn(f"order-row-{done.pk}", body)
        self.assertIn(reverse("orders:seller_dashboard_orders") + "?relance=1", body)
        fragment = self.fragment("?relance=1")
        self.assertNotIn(f"order-row-{done.pk}", fragment)
        self.assertIn(f"order-row-{done.pk}", self.fragment())

    def test_row_refreshed_after_an_action_keeps_the_badge(self) -> None:
        order = place_order(self.sale, self.product)
        resp = self.client.post(reverse("orders:seller_order_advance_status", args=[order.pk]))
        self.assertContains(resp, SEND)

    def test_a_suspended_shop_gets_no_send_button(self) -> None:
        place_order(self.sale, self.product)
        self.seller.is_active = False
        self.seller.save()
        body = self.page()
        self.assertIn("Confirmation cliente", body)
        self.assertNotIn(SEND, body)


class FlagOffDashboardTests(DashboardBase):
    def test_nothing_visible_when_the_flag_is_off(self) -> None:
        with ON:
            place_order(self.sale, self.product)
        body = self.page("?relance=1")
        for text in (SEND, "Confirmation cliente", "À relancer", "/c/"):
            self.assertNotIn(text, body)
        self.assertIn("order-row-", body)


@ON
@override_settings(DISTRIB_ENABLED=True)
class DistribOrdersTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.distributor, self.seller, sale, product = make_distrib_product(
            om="+22376000009", reseller_phone="+22370000002"
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.order = place_order(sale, product)
        self.client = Client()

    def test_the_reseller_gets_no_send_button(self) -> None:
        self.client.force_login(self.seller.user)
        body = self.client.get(reverse("orders:seller_dashboard")).content.decode()
        self.assertIn("En attente", body)
        self.assertNotIn(SEND, body)
        self.assertNotIn(self.order.client_confirmation_token, body)
        self.assertIn("part du grossiste", body)

    def test_the_distributor_sends_the_request_with_his_payment_number(self) -> None:
        self.client.force_login(self.distributor.user)
        body = self.client.get(reverse("distrib:orders")).content.decode()
        self.assertIn(SEND, body)
        recipient, text = message_of(body)
        self.assertEqual(recipient, "22366554433")
        self.assertIn(self.order.client_confirmation_token, text)
        self.assertIn("+223 76 00 00 09", text)
        self.assertNotIn("70 00 00 02", text)
        self.assertNotIn("70000002", text)

    def test_the_distributor_has_a_follow_up_filter(self) -> None:
        self.client.force_login(self.distributor.user)
        url = reverse("distrib:orders")
        self.assertContains(self.client.get(url), "À relancer")
        marker = f"Commande n° {self.order.pk}"
        self.assertContains(self.client.get(url + "?relance=1"), marker)
        confirm_by_client(self.order.pk)
        self.assertNotContains(self.client.get(url + "?relance=1"), marker)
        self.assertContains(self.client.get(url), marker)

    def test_nothing_on_the_distributor_screen_when_the_flag_is_off(self) -> None:
        self.client.force_login(self.distributor.user)
        with override_settings(CLIENT_CONFIRMATION_ENABLED=False):
            body = self.client.get(reverse("distrib:orders")).content.decode()
        self.assertNotIn(SEND, body)
        self.assertNotIn("Confirmation cliente", body)
        self.assertNotIn("À relancer", body)


class InternationalDigitsTests(TestCase):
    def test_spellings(self) -> None:
        for raw in ("66 55 44 33", "+223 66 55 44 33", "0022366554433", "22366554433"):
            self.assertEqual(international_digits(raw), "22366554433", raw)
        self.assertEqual(international_digits(""), "")
