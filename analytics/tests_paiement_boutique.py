"""SPEC_06 F3.2 (décision du 06/12) : sous « Commander », une boutique indépendante
n'affiche un numéro que si la vendeuse a saisi son numéro de paiement ; jamais le numéro de
connexion. Et le bloc de confirmation du tiroir de commande n'existe que sous drapeau."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from products.models import FlashSaleProduct, Product

LINE = "Paiement sur le numéro"
LOGIN_PHONE = "+22370000001"


class PaymentPhoneLineTests(TestCase):
    def setUp(self):
        cache.clear()
        self.seller = make_seller(LOGIN_PHONE)
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            title="Vente numero",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.LIVE,
            owner=self.seller,
        )
        product = Product.objects.create(
            owner=self.seller, name="Sac", price=Decimal("4500"),
            stock_available=5, stock_initial=5,
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=product)

    def _page(self):
        cache.clear()
        return self.client.get(f"/f/{self.sale.public_slug}/").content.decode()

    def test_nothing_shown_without_payment_phone(self):
        html = self._page()
        self.assertNotIn(LINE, html)
        self.assertNotIn("payment-phone-line", html)

    def test_login_phone_never_shown_under_order_button(self):
        html = self._page()
        start = html.find('id="order-cta-')
        self.assertNotEqual(start, -1)
        self.assertNotIn("70000001", html[start : start + 1500])

    def test_payment_phone_shown_when_filled(self):
        self.seller.payment_phone = "+22376123456"
        self.seller.save(update_fields=["payment_phone"])
        html = self._page()
        self.assertIn(f"{LINE} +22376123456", html)
        self.assertEqual(html.count("payment-phone-line"), 1)

    def test_error_block_sits_right_above_the_order_button(self):
        # F-238 : en haut du tiroir, le message etait hors de l'ecran.
        html = self._page()
        button = html.index('@click="submitOrder()"')
        error = html.index('x-text="orderError"')
        self.assertLess(error, button)
        self.assertLess(button - error, 300)
        self.assertIn('role="alert"', html[error - 300 : error + 100])


class DrawerConfirmationBlockTests(TestCase):
    def setUp(self):
        cache.clear()
        seller = make_seller("+22370000002")
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            title="Vente tiroir",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.LIVE,
            owner=seller,
        )
        product = Product.objects.create(
            owner=seller, name="Robe", price=Decimal("4500"),
            stock_available=5, stock_initial=5,
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=product)

    def _page(self):
        cache.clear()
        return self.client.get(f"/f/{self.sale.public_slug}/").content.decode()

    def test_order_sent_message_uses_tu_with_accents(self):
        # F-205
        html = self._page()
        self.assertIn("Tu seras contacté au", html)
        self.assertIn("La boutique t'appellera pour confirmer la livraison.", html)
        self.assertNotIn("Vous serez contact", html)

    @override_settings(CLIENT_CONFIRMATION_ENABLED=False)
    def test_absent_when_flag_off(self):
        self.assertNotIn("drawer-confirmation", self._page())

    @override_settings(CLIENT_CONFIRMATION_ENABLED=True)
    def test_present_when_flag_on_without_inline_script_or_csrf(self):
        html = self._page()
        self.assertIn("drawer-confirmation", html)
        self.assertIn("Voir et confirmer ma commande", html)
        # page servie en cache : aucun jeton CSRF dans son HTML
        self.assertNotIn("csrfmiddlewaretoken", html)


class PaymentNumberFreshnessTests(TestCase):
    """F-237 : une cliente deja venue ne doit pas garder l'ancien numero (ETag)."""

    def setUp(self):
        cache.clear()
        self.seller = make_seller("+22370000003")
        self.seller.payment_phone = "+22376000001"
        self.seller.save(update_fields=["payment_phone"])
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            title="Vente fraiche",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.LIVE,
            owner=self.seller,
        )
        product = Product.objects.create(
            owner=self.seller, name="Sac", price=Decimal("4500"),
            stock_available=5, stock_initial=5,
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=product)

    def test_new_number_is_served_to_a_returning_visitor(self):
        url = f"/f/{self.sale.public_slug}/"
        etag = self.client.get(url)["ETag"]
        self.assertEqual(self.client.get(url, HTTP_IF_NONE_MATCH=etag).status_code, 304)
        self.seller.payment_phone = "+22376000002"
        self.seller.save(update_fields=["payment_phone", "updated_at"])
        response = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
        self.assertContains(response, f"{LINE} +22376000002")
