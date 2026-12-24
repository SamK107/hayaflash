"""Apres une hausse de stock, la page de la vente ne montre plus « 12/8 »."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale
from products.services.crud import adjust_stock, attach_product_to_sale, create_product


class StockDisplayTests(TestCase):
    def setUp(self) -> None:
        self.seller = make_seller("+22370000001")
        start = timezone.now() + timedelta(days=1)
        self.sale = FlashSale.objects.create(owner=self.seller, title="V", start_time=start, end_time=start + timedelta(hours=1))
        self.product = create_product(owner=self.seller, name="Sac", price=Decimal("5000"), stock=8)
        attach_product_to_sale(flash_sale=self.sale, product=self.product)
        self.client.force_login(self.seller.user)

    def page(self) -> str:
        return self.client.get(reverse("flash_sales:detail", args=[self.sale.pk])).content.decode()

    def test_a_stock_raise_shows_a_full_bar_and_a_consistent_fraction(self) -> None:
        adjust_stock(product=self.product, new_stock_available=12)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_percentage, 100)
        html = self.page()
        self.assertIn("12/12", html)
        self.assertNotIn("12/8", html)

    def test_after_sales_the_fraction_is_unchanged(self) -> None:
        from products.models import Product

        Product.objects.filter(pk=self.product.pk).update(stock_available=3)
        self.assertIn("3/8", self.page())
