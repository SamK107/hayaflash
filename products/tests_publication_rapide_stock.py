"""F-183 : la publication rapide ne doit pas effacer les ventes passees pendant la saisie."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from flash_sales.models import FlashSaleStatus
from products.models import Product
from products.tests_adjust_stock_concurrency import AdjustStockFixture
from products.services.crud import create_product


class StaleStockTests(AdjustStockFixture, TestCase):
    def setUp(self):
        self.make_fixture()
        # F-192 : une vente en cours n'accepte pas de nouveau produit.
        self.sale.status = FlashSaleStatus.SCHEDULED
        self.sale.start_time = timezone.now() + timedelta(days=1)
        self.sale.end_time = self.sale.start_time + timedelta(hours=1)
        self.sale.save(update_fields=["status", "start_time", "end_time"])
        self.bag = create_product(owner=self.seller, name="Sac", price=Decimal("3000"), stock=10)
        self.api = APIClient()
        self.api.force_authenticate(user=self.seller.user)
        self.url = reverse("flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": self.sale.pk})

    def stock(self) -> int:
        return Product.objects.get(pk=self.bag.pk).stock_available

    def post(self, **mutation):
        return self.api.post(self.url, {"mutations": [{"product_id": self.bag.pk, **mutation}]}, format="json")

    def test_an_order_taken_during_typing_is_not_erased(self):
        Product.objects.filter(pk=self.bag.pk).update(stock_available=8)  # deux articles vendus
        res = self.post(stock=20, stock_seen=10)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data["errors"][0]["code"], "stock_changed")
        self.assertIn("il en reste 8", res.data["errors"][0]["error"])
        self.assertEqual(self.stock(), 8)
        self.assertFalse(self.sale.flash_sale_products.filter(product=self.bag).exists())

    def test_a_new_stock_is_applied_when_nothing_moved(self):
        self.assertEqual(self.post(stock=20, stock_seen=10).status_code, 200)
        self.assertEqual(self.stock(), 20)

    def test_without_a_stock_the_stock_is_untouched(self):
        Product.objects.filter(pk=self.bag.pk).update(stock_available=8)
        self.assertEqual(self.post(promo_price="2500").status_code, 200)
        self.assertEqual(self.stock(), 8)
