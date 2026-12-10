"""F-190 : aucun plan payant propose a une boutique maison."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale

NOTICE = "Plan inclus : boutique maison"
OFFERS = ("/seller/abonnement/checkout/", "Passer au plan", "Voir les plans", "Voir les offres")


class HouseShopScreenTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.client.force_login(self.seller.user)

    def make_house(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])

    def use_up_quota(self) -> None:
        now = timezone.now()
        for i in range(3):
            start = now + timedelta(hours=3 * i + 1)
            FlashSale.objects.create(owner=self.seller, title=f"V{i}", start_time=start, end_time=start + timedelta(hours=1))

    def assert_no_offer(self, url: str) -> None:
        html = self.client.get(url).content.decode()
        self.assertIn(NOTICE, html, url)
        for offer in OFFERS:
            self.assertNotIn(offer, html, f"{url} : {offer}")

    def test_no_offer_on_any_screen(self) -> None:
        self.make_house()
        self.use_up_quota()
        for name in ("subscriptions:subscription", "seller_settings", "flash_sales:list", "flash_sales:create", "flash_sales:analytics"):
            self.assert_no_offer(reverse(name))

    def test_checkout_by_direct_address_goes_back(self) -> None:
        self.make_house()
        response = self.client.get(reverse("subscriptions:checkout", args=["pro"]))
        self.assertRedirects(response, reverse("subscriptions:subscription"), fetch_redirect_response=False)

    def test_an_ordinary_shop_still_sees_the_offers(self) -> None:
        html = self.client.get(reverse("subscriptions:subscription")).content.decode()
        self.assertIn("Passer au plan", html)
        self.assertNotIn(NOTICE, html)
