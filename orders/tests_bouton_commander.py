"""F-196 : un seul « Confirmer » dans le parcours cliente ; le tiroir envoie avec « Commander »."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from products.models import FlashSaleProduct, Product


class DrawerSubmitButtonTests(TestCase):
    def test_drawer_button_says_commander(self) -> None:
        cache.clear()
        seller = make_seller("+22370000001")
        now = timezone.now()
        sale = FlashSale.objects.create(
            owner=seller, title="Vente", start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1), status=FlashSaleStatus.LIVE,
        )
        product = Product.objects.create(owner=seller, name="Sac", price=5000, stock_initial=3, stock_available=3)
        FlashSaleProduct.objects.create(flash_sale=sale, product=product)
        html = self.client.get(f"/f/{sale.public_slug}/").content.decode()
        self.assertIn('<span x-show="!submitting">Commander</span>', html)
        self.assertNotIn("Confirmer la commande", html)
