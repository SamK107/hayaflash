"""Badge « Haya Boutique » : les boutiques maison le portent a cote de leur nom, pour les clientes."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.testing_confirmation import make_sale, place_order

MARK = 'data-testid="house-badge"'
LABEL = "Haya Boutique"


@override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False)
class HouseShopBadgeTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.seller.business_name = "Haya Sélection Mode"
        self.seller.save(update_fields=["business_name"])
        self.sale, self.product = make_sale(self.seller)

    def _house(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        cache.clear()

    def _get(self, url: str, **headers):
        return self.client.get(url, **headers)

    def _html(self, url: str) -> str:
        return self._get(url).content.decode()

    def _sale_url(self) -> str:
        return f"/f/{self.sale.public_slug}/"

    def _shop_url(self) -> str:
        return reverse("public_seller", args=[self.seller.public_slug])

    def _market_url(self) -> str:
        return reverse("flash_sale_calendar")

    def _move(self, *, start: timedelta, end: timedelta, status) -> None:
        now = timezone.now()
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=now + start, end_time=now + end, status=status
        )
        cache.clear()

    def _assert_badge(self, url: str) -> None:
        html = self._html(url)
        self.assertIn(MARK, html)
        self.assertIn(LABEL, html)
        self.assertIn("Haya Sélection Mode", html)  # le nom reste

    # ── Page de vente ─────────────────────────────────────────────────────

    def test_sale_page(self) -> None:
        self._house()
        self._assert_badge(self._sale_url())

    def test_ended_sale_page(self) -> None:
        self._house()
        self._move(start=timedelta(hours=-3), end=timedelta(minutes=-10), status=FlashSaleStatus.COMPLETED)
        self._assert_badge(self._sale_url())

    # ── Page boutique ─────────────────────────────────────────────────────

    def test_shop_page(self) -> None:
        self._house()
        self._assert_badge(self._shop_url())

    # ── Marche : en direct, prochaine vente, terminee ─────────────────────

    def test_market_live_card(self) -> None:
        self._house()
        self._assert_badge(self._market_url())

    def test_market_next_sale(self) -> None:
        self._house()
        self._move(start=timedelta(minutes=30), end=timedelta(hours=2), status=FlashSaleStatus.SCHEDULED)
        self._assert_badge(self._market_url())

    def test_market_upcoming_row(self) -> None:
        """La deuxieme vente a venir est une ligne, pas la vedette."""
        other = make_seller("+22370000002", "Awa")
        other_sale, _ = make_sale(other, name="Autre sac")
        now = timezone.now()
        FlashSale.objects.filter(pk=other_sale.pk).update(
            start_time=now + timedelta(minutes=20), end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.SCHEDULED,
        )
        self._house()
        self._move(start=timedelta(minutes=40), end=timedelta(hours=2), status=FlashSaleStatus.SCHEDULED)
        self.assertEqual(self._html(self._market_url()).count(MARK), 1)

    def test_market_ended_card(self) -> None:
        self._house()
        self._move(start=timedelta(hours=-3), end=timedelta(minutes=-10), status=FlashSaleStatus.COMPLETED)
        self._assert_badge(self._market_url())

    def test_market_does_not_query_once_per_sale(self) -> None:
        def count() -> int:
            cache.clear()
            with CaptureQueriesContext(connection) as ctx:
                self._get(self._market_url())
            return sum("accounts_sellerprofile" in q["sql"] for q in ctx.captured_queries)

        one = count()
        for index in range(3):
            make_sale(make_seller(f"+2237000010{index}", f"V{index}"), name=f"Sac {index}")
        self.assertEqual(count(), one)

    # ── Confirmation ──────────────────────────────────────────────────────

    def test_confirmation_page(self) -> None:
        self._house()
        order = place_order(self.sale, self.product)
        self._assert_badge(f"/c/{order.client_confirmation_token}/")

    # ── Autres boutiques, cache ───────────────────────────────────────────

    def test_no_badge_for_other_shops(self) -> None:
        order = place_order(self.sale, self.product)
        for url in (self._sale_url(), self._shop_url(), self._market_url(),
                    f"/c/{order.client_confirmation_token}/"):
            self.assertNotIn(MARK, self._html(url), url)

    def test_marking_the_shop_changes_the_shop_page_etag(self) -> None:
        before = self._get(self._shop_url())["ETag"]
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        after = self._get(self._shop_url(), HTTP_IF_NONE_MATCH=before)
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(after["ETag"], before)
