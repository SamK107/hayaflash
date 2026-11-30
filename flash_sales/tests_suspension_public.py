"""Boutique suspendue : ses ventes sortent de l'API publique et du sitemap."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile, User
from core.sitemaps import FlashSaleSitemap
from flash_sales.models import FlashSale, FlashSaleStatus


def _shop(phone: str, name: str) -> SellerProfile:
    user = User.objects.create_user(phone=phone, password="x", display_name=name)
    return SellerProfile.objects.create(user=user, business_name=name)


def _sale(shop: SellerProfile, title: str, *, starts_in: timedelta, status: str) -> FlashSale:
    start = timezone.now() + starts_in
    return FlashSale.objects.create(
        owner=shop, title=title, start_time=start, end_time=start + timedelta(hours=1), status=status
    )


class SuspendedShopPublicListingTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.shop = _shop("+22370000901", "Boutique suspendue")
        other = _shop("+22370000902", "Boutique active")
        live = {"starts_in": timedelta(minutes=-10), "status": FlashSaleStatus.LIVE}
        soon = {"starts_in": timedelta(days=1), "status": FlashSaleStatus.SCHEDULED}
        self.hidden = [_sale(self.shop, "Directe", **live), _sale(self.shop, "A venir", **soon)]
        self.visible = _sale(other, "Visible", **live)
        SellerProfile.objects.filter(pk=self.shop.pk).update(is_active=False)

    def _listed(self) -> set[str]:
        response = self.client.get(reverse("api-flash-sales-list"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        return {row["public_slug"] for row in (data["results"] if isinstance(data, dict) else data)}

    def _detail_status(self, sale: FlashSale) -> int:
        return self.client.get(
            reverse("api-flash-sales-detail", kwargs={"slug": sale.public_slug})
        ).status_code

    def test_api_list_hides_suspended_shop_sales(self) -> None:
        self.assertEqual(self._listed(), {self.visible.public_slug})

    def test_api_detail_returns_404_for_suspended_shop(self) -> None:
        for sale in self.hidden:
            with self.subTest(sale=sale.title):
                self.assertEqual(self._detail_status(sale), 404)
        self.assertEqual(self._detail_status(self.visible), 200)

    def test_sitemap_hides_suspended_shop_sales(self) -> None:
        self.assertEqual(list(FlashSaleSitemap().items()), [self.visible])

    def test_reactivation_restores_api_and_sitemap(self) -> None:
        SellerProfile.objects.filter(pk=self.shop.pk).update(is_active=True)
        self.assertEqual(len(self._listed()), 3)
        self.assertEqual(self._detail_status(self.hidden[0]), 200)
        self.assertEqual(len(FlashSaleSitemap().items()), 3)
