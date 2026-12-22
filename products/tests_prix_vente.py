"""Cote vendeur : prix normal et prix promo de la vente visibles ensemble."""

from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile, User
from flash_sales.models import FlashSale
from products.models import FlashSaleProduct, Product


class SellerSalePriceTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            phone="+22370000951", password="x", display_name="Awa"
        )
        seller, _ = SellerProfile.objects.get_or_create(user=user)
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=seller,
            title="Vente",
            start_time=now + timedelta(hours=1),
            end_time=now + timedelta(hours=2),
        )
        self.product = Product.objects.create(
            owner=seller, name="Sandale", price=10000, stock_initial=3, stock_available=3
        )
        self.link = FlashSaleProduct.objects.create(
            flash_sale=self.sale, product=self.product, promo_price=7000
        )
        self.client.force_login(user)
        self.edit_url = reverse("products:edit", args=[self.sale.pk, self.product.pk])
        self.detail_url = reverse("flash_sales:detail", args=[self.sale.pk])

    def test_edit_form_shows_both_prices(self):
        response = self.client.get(self.edit_url)
        self.assertContains(response, "Prix normal (FCFA)")
        self.assertContains(response, "Dans cette vente : 7")
        self.assertContains(response, "Changer le prix promo")

    def test_sale_page_strikes_the_normal_price(self):
        response = self.client.get(self.detail_url)
        self.assertContains(response, "Prix normal </span>10")

    def test_without_promo_nothing_is_added(self):
        FlashSaleProduct.objects.filter(pk=self.link.pk).update(promo_price=None)
        self.assertNotContains(self.client.get(self.edit_url), "Dans cette vente")
        self.assertNotContains(self.client.get(self.detail_url), "Prix normal </span>")
