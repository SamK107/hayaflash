"""Regle 9 (28/12/2026) : une boutique maison n'affiche aucun numero de paiement aux clientes.

Trois endroits : page de vente (sous « Commander »), page de confirmation, message WhatsApp.
Les donnees restent (numeros, numero fige sur la commande) ; les autres boutiques ne changent pas.
"""

from __future__ import annotations

from urllib.parse import unquote

from django.core.cache import cache
from django.test import TestCase, override_settings

from delivery.services.delivery import advance_delivery
from orders.models import Order
from orders.services.client_confirmation import send_request_url
from orders.testing_confirmation import make_distrib_product, place_order

TEXT = "Paiement à la livraison : espèces ou mobile money, après avoir vu l&#x27;article."
PLAIN_TEXT = "Paiement à la livraison : espèces ou mobile money, après avoir vu l'article."
OM = "+22376000009"
OWN = "+22375000001"


def digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


@override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False)
class HouseShopPaymentDisplayTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.distributor, self.seller, self.sale, self.product = make_distrib_product(om=OM)

    def _house(self, value=True) -> None:
        self.seller.is_house_shop = value
        self.seller.save(update_fields=["is_house_shop"])
        self.sale.owner.refresh_from_db()

    def _order(self) -> Order:
        return place_order(self.sale, self.product)

    def _sale_page(self, **headers):
        return self.client.get(f"/f/{self.sale.public_slug}/", **headers)

    def _confirmation_page(self, order) -> str:
        return self.client.get(f"/c/{order.client_confirmation_token}/").content.decode()

    def _message(self, order) -> str:
        return unquote(send_request_url(order, lambda path: f"https://hf.test{path}"))

    # ── Page de vente ─────────────────────────────────────────────────────

    def test_sale_page_of_house_shop_shows_the_text_and_no_number(self) -> None:
        self._house()
        html = self._sale_page().content.decode()
        self.assertIn(TEXT, html)
        self.assertNotIn("om-pay-line", html)
        self.assertNotIn("76000009", html.replace(" ", ""))

    def test_sale_page_of_house_shop_hides_its_own_payment_phone(self) -> None:
        """Article propre a la boutique (pas d'un grossiste) : son numero n'apparait pas non plus."""
        self._house()
        self.product.distrib_import.delete()
        self.seller.payment_phone = OWN
        self.seller.save(update_fields=["payment_phone"])
        html = self._sale_page().content.decode()
        self.assertIn(TEXT, html)
        self.assertNotIn("payment-phone-line", html)
        self.assertNotIn("75000001", html.replace(" ", ""))

    def test_sale_page_of_other_shop_is_unchanged(self) -> None:
        html = self._sale_page().content.decode()
        self.assertIn("om-pay-line", html)
        self.assertNotIn(TEXT, html)

    def test_marking_the_shop_changes_the_page_etag(self) -> None:
        """Meme sans aucun numero a masquer : un ancien 304 ne doit pas garder l'ancien texte."""
        self.distributor.orange_money_number = ""
        self.distributor.save(update_fields=["orange_money_number"])
        before = self._sale_page()["ETag"]
        self._house()
        after = self._sale_page(HTTP_IF_NONE_MATCH=before)
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(after["ETag"], before)

    # ── Page de confirmation ─────────────────────────────────────────────

    def test_confirmation_page_of_house_shop(self) -> None:
        self._house()
        html = self._confirmation_page(self._order())
        self.assertIn(TEXT, html)
        self.assertNotIn("76000009", html.replace(" ", ""))
        self.assertNotIn("Numéro qui recevra le paiement", html)

    def test_confirmation_error_of_house_shop_shows_no_number(self) -> None:
        self._house()
        order = self._order()
        advance_delivery(user=self.seller.user, delivery_id=order.delivery.pk, action="confirm", payload={})
        advance_delivery(
            user=self.seller.user, delivery_id=order.delivery.pk,
            action="start_delivery", payload={"assigned_to": "Moussa"},
        )
        response = self.client.post(f"/c/{order.client_confirmation_token}/annuler/")
        self.assertEqual(response.status_code, 409)
        html = response.content.decode()
        self.assertNotIn("Contacte ce numéro", html)
        self.assertNotIn("76000009", html.replace(" ", ""))
        self.assertIn(TEXT, html)

    def test_confirmation_page_of_other_shop_is_unchanged(self) -> None:
        html = self._confirmation_page(self._order())
        self.assertIn("Numéro qui recevra le paiement", html)
        self.assertNotIn(TEXT, html)

    # ── Message WhatsApp ─────────────────────────────────────────────────

    def test_whatsapp_message_of_house_shop(self) -> None:
        self._house()
        message = self._message(self._order())
        self.assertIn(PLAIN_TEXT, message)
        self.assertNotIn("Orange Money", message)
        self.assertNotIn("76000009", digits(message.replace("+223", " ")))

    def test_whatsapp_message_of_other_shop_is_unchanged(self) -> None:
        message = self._message(self._order())
        self.assertIn("Numéro qui recevra le paiement (Orange Money)", message)
        self.assertNotIn(PLAIN_TEXT, message)

    # ── Donnees conservees ───────────────────────────────────────────────

    def test_no_data_is_removed(self) -> None:
        self._house()
        order = self._order()
        self.assertEqual(order.payment_phone_snapshot, OM)
        self.distributor.refresh_from_db()
        self.assertEqual(self.distributor.orange_money_number, OM)
