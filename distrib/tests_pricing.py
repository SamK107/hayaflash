"""F-195 : prix sous le prix conseille (alerte) et sous le prix de gros (vente a perte).

Meme regle a l'import, a la modification du prix et pour le prix promo : jamais de
blocage, mais une confirmation qui correspond au niveau de l'alerte.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from distrib.models import ImportedProduct
from distrib.services import allocation, pricing
from distrib.tests_allocation import Base
from flash_sales.models import FlashSale, FlashSaleStatus
from products.models import FlashSaleProduct, Product

# make_wholesale : prix de gros 3000, prix conseille 4500.


@override_settings(DISTRIB_ENABLED=True)
class AlertLevelTests(Base):
    def test_levels(self):
        for price, level in ((4500, None), (6000, None), (4499, "below_advised"), (3000, "below_advised"), (2999, "loss")):
            alert = pricing.price_alert(self.wp, price)
            self.assertEqual(alert and alert["level"], level, price)

    def test_loss_message_gives_the_amount_lost(self):
        self.assertIn("500 FCFA", pricing.price_alert(self.wp, 2500)["message"])

    def test_own_product_never_alerts(self):
        own = Product.objects.create(owner=self.invite.seller, name="Sac", price=100, stock_initial=1, stock_available=1)
        self.assertIsNone(pricing.product_price_alert(own, 1))


@override_settings(DISTRIB_ENABLED=True)
class ImportTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.invite.seller.user)
        self.url = f"/distrib/mes-grossistes/{self.invite.pk}/"

    def post(self, price, confirm=None):
        data = {"retail_price": str(price)}
        if confirm:
            data["price_confirm"] = confirm
        return self.client.post(f"{self.url}importer/{self.wp.pk}/", data)

    def test_below_advised_asks_then_accepts(self):
        response = self.post(4000)
        self.assertContains(response, "sous le prix conseillé")
        self.assertContains(response, 'name="price_confirm" value="below_advised"')
        self.assertEqual(ImportedProduct.objects.count(), 0)
        self.assertRedirects(self.post(4000, "below_advised"), self.url)
        self.assertEqual(ImportedProduct.objects.get().product.price, Decimal("4000"))

    def test_loss_needs_its_own_confirmation(self):
        response = self.post(2000, "below_advised")
        self.assertContains(response, "Vente à perte")
        self.assertEqual(ImportedProduct.objects.count(), 0)
        self.post(2000, "loss")
        self.assertEqual(ImportedProduct.objects.get().product.price, Decimal("2000"))

    def test_interface_says_advised_price_not_minimum(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("conseillé", html)
        self.assertNotIn("minimum", html.lower())


class ShopBase(Base):
    def setUp(self):
        super().setUp()
        self.seller = self.invite.seller
        self.imported = allocation.import_product(
            invite=self.invite, wholesale_product=self.wp, retail_price=5000, actor=self.d.user, quantity=5
        )
        self.product = self.imported.product
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=self.seller, title="Vente", start_time=now + timedelta(hours=1),
            end_time=now + timedelta(hours=2), status=FlashSaleStatus.SCHEDULED,
        )
        self.client.force_login(self.seller.user)


@override_settings(DISTRIB_ENABLED=True)
class PromoPriceTests(ShopBase):
    def publish(self, promo, confirm=None):
        mutation = {"product_id": self.product.pk, "promo_price": promo}
        if confirm:
            mutation["price_confirm"] = confirm
        return self.client.post(
            reverse("flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": self.sale.pk}),
            {"mutations": [mutation]}, content_type="application/json",
        )

    def test_promo_below_advised_asks_then_accepts(self):
        response = self.publish(4000)
        self.assertEqual(response.status_code, 400)
        error = response.json()["errors"][0]
        self.assertEqual((error["code"], error["level"]), ("price_confirm", "below_advised"))
        self.assertFalse(FlashSaleProduct.objects.exists())
        self.assertEqual(self.publish(4000, "below_advised").status_code, 200)
        self.assertEqual(FlashSaleProduct.objects.get().promo_price, Decimal("4000"))

    def test_promo_at_a_loss_needs_the_loss_confirmation(self):
        self.assertEqual(self.publish(2000, "below_advised").json()["errors"][0]["level"], "loss")
        self.assertEqual(self.publish(2000, "loss").status_code, 200)

    def test_unchanged_promo_is_not_asked_again(self):
        self.publish(4000, "below_advised")
        self.assertEqual(self.publish(4000).status_code, 200)

    def test_normal_promo_passes_without_question(self):
        self.assertEqual(self.publish(4600).status_code, 200)


@override_settings(DISTRIB_ENABLED=True)
class EditPriceTests(ShopBase):
    def setUp(self):
        super().setUp()
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product)
        self.url = reverse("products:edit", args=[self.sale.pk, self.product.pk])

    def post(self, price, confirm=None):
        data = {"name": self.product.name, "price": str(price), "stock_initial": "5", "unit": "piece", "display_order": "0", "description": ""}
        if confirm:
            data["price_confirm"] = confirm
        return self.client.post(self.url, data)

    def price(self):
        return Product.objects.get(pk=self.product.pk).price

    def test_lower_price_asks_then_accepts(self):
        self.assertContains(self.post(4000), 'name="price_confirm" value="below_advised"')
        self.assertEqual(self.price(), Decimal("5000"))
        self.assertEqual(self.post(4000, "below_advised").status_code, 302)
        self.assertEqual(self.price(), Decimal("4000"))


@override_settings(DISTRIB_ENABLED=True)
class WholesalerStockPageTests(ShopBase):
    def test_low_promo_price_is_shown_to_the_wholesaler(self):
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product, promo_price=4000)
        self.client.force_login(self.d.user)
        self.assertContains(self.client.get("/distrib/stock/"), "sous le prix conseillé")

    def test_loss_is_named(self):
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product, promo_price=2000)
        self.client.force_login(self.d.user)
        self.assertContains(self.client.get("/distrib/stock/"), "sous le prix de gros")
