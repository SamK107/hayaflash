"""Compteurs publics de boutique : rien sous 10 commandes."""

from __future__ import annotations

from django.core.cache import cache
from django.urls import reverse

from analytics.aggregators.seller_stats import PUBLIC_COUNT_MIN_ORDERS
from analytics.tests import ViralGrowthFixture
from orders.services.create_order import create_order
from products.models import Product


class PublicCountsTests(ViralGrowthFixture):
    def _pages(self):
        cache.clear()
        shop = self.client.get(reverse("public_seller", args=[self.seller.public_slug]))
        sale = self.client.get(reverse("public_flash_sale", args=[self.sale.public_slug]))
        return shop, sale

    def test_counts_appear_only_from_the_threshold(self):
        Product.objects.filter(pk=self.product.pk).update(stock_available=50, stock_initial=50)
        for _ in range(PUBLIC_COUNT_MIN_ORDERS - 1):
            create_order(self._payload())
        shop, sale = self._pages()
        self.assertNotContains(shop, "shop-counts")
        self.assertNotContains(sale, "9 commandes</span>")

        create_order(self._payload())
        shop, sale = self._pages()
        self.assertContains(shop, "10 commandes · ")
        self.assertContains(sale, "10 commandes</span>")
