"""F-192 : vente en cours = stock en hausse seulement ; vente terminee = lecture seule.

Tous les refus sont verifies par les adresses directes (vues et API), pas par les boutons.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from products.models import FlashSaleProduct, Product
from products.services.crud import attach_product_to_sale, create_product


class Fixture(TestCase):
    def setUp(self) -> None:
        self.seller = make_seller("+22370000001")
        now = timezone.now()
        self.live = self.make_sale(now - timedelta(minutes=5), now + timedelta(hours=1), FlashSaleStatus.LIVE)
        self.later = self.make_sale(now + timedelta(days=1), now + timedelta(days=1, hours=2))
        self.over = self.make_sale(now - timedelta(days=2), now - timedelta(days=2, hours=-2), FlashSaleStatus.CLOSED)
        self.bag = create_product(owner=self.seller, name="Sac", price=Decimal("5000"), stock=10)
        self.other = create_product(owner=self.seller, name="Robe", price=Decimal("7000"), stock=4)
        attach_product_to_sale(flash_sale=self.live, product=self.bag, promo_price=4000)
        attach_product_to_sale(flash_sale=self.over, product=self.other)
        self.api = APIClient()
        self.api.force_authenticate(user=self.seller.user)
        self.client.force_login(self.seller.user)

    def make_sale(self, start, end, status=FlashSaleStatus.SCHEDULED) -> FlashSale:
        return FlashSale.objects.create(
            owner=self.seller, title="Vente", start_time=start, end_time=end, status=status
        )

    def call(self, name: str, sale: FlashSale, data: dict):
        return self.api.post(reverse(f"flashsaleproduct-{name}", kwargs={"flash_sale_pk": sale.pk}), data, format="json")

    def update(self, sale: FlashSale, product: Product, **mutation):
        return self.call("bulk-update", sale, {"mutations": [{"product_id": product.pk, **mutation}]})

    def stock(self, product: Product) -> int:
        return Product.objects.get(pk=product.pk).stock_available


class LiveSaleTests(Fixture):
    def test_stock_can_go_up(self) -> None:
        res = self.update(self.live, self.bag, promo_price="4000", stock=15, stock_seen=10)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.stock(self.bag), 15)

    def test_stock_cannot_go_down(self) -> None:
        res = self.update(self.live, self.bag, promo_price="4000", stock=9, stock_seen=10)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn("seulement augmenter", res.data["errors"][0]["error"])
        self.assertEqual(self.stock(self.bag), 10)

    def test_promo_price_cannot_change_or_disappear(self) -> None:
        for mutation in ({"promo_price": "3000"}, {}):
            res = self.update(self.live, self.bag, **mutation)
            self.assertEqual(res.status_code, 400, res.data)
            self.assertIn("prix ne peut pas être modifié", res.data["errors"][0]["error"])
        self.assertEqual(FlashSaleProduct.objects.get(flash_sale=self.live).promo_price, Decimal("4000"))

    def test_product_cannot_be_hidden(self) -> None:
        res = self.update(self.live, self.bag, promo_price="4000", is_active=False)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertTrue(FlashSaleProduct.objects.get(flash_sale=self.live).is_active)

    def test_no_product_can_be_added(self) -> None:
        count = Product.objects.count()
        existing = self.update(self.live, self.other)
        new = self.call("bulk-update", self.live, {"mutations": [{"product_new": {"name": "X", "price": "100", "stock": 1}}]})
        copy = self.call("duplicate-from", self.live, {"previous_sale_id": self.over.pk})
        self.assertEqual([existing.status_code, new.status_code, copy.status_code], [400, 400, 409])
        self.assertEqual(FlashSaleProduct.objects.filter(flash_sale=self.live).count(), 1)
        self.assertEqual(Product.objects.count(), count)

    def test_add_page_is_refused_even_by_direct_address(self) -> None:
        url = reverse("products:create", args=[self.live.pk])
        data = {"name": "X", "price": "100", "stock_initial": "1", "unit": "piece", "display_order": "0"}
        for response in (self.client.get(url), self.client.post(url, data)):
            self.assertRedirects(response, reverse("flash_sales:detail", args=[self.live.pk]), fetch_redirect_response=False)
        self.assertEqual(FlashSaleProduct.objects.filter(flash_sale=self.live).count(), 1)

    def edit(self, sale: FlashSale, price: str, name: str = "Sac"):
        data = {"name": name, "price": price, "stock_initial": "10", "unit": "piece", "display_order": "0"}
        return self.client.post(reverse("products:edit", args=[sale.pk, self.bag.pk]), data)

    def test_edit_page_refuses_a_new_price_but_accepts_a_new_name(self) -> None:
        self.assertContains(self.edit(self.live, "1000"), "prix ne peut pas être modifié")
        self.assertEqual(Product.objects.get(pk=self.bag.pk).price, Decimal("5000"))
        self.assertEqual(self.edit(self.live, "5000", name="Sac cuir").status_code, 302)
        self.assertEqual(Product.objects.get(pk=self.bag.pk).name, "Sac cuir")

    def test_another_sale_is_no_way_around(self) -> None:
        attach_product_to_sale(flash_sale=self.later, product=self.bag)
        self.assertContains(self.edit(self.later, "1000"), "prix ne peut pas être modifié")
        self.assertEqual(self.update(self.later, self.bag, stock=1).status_code, 400)
        self.assertEqual(self.stock(self.bag), 10)

    def test_product_cannot_be_hidden_or_deleted_from_the_catalog(self) -> None:
        hide = self.call("archive-product", self.later, {"product_id": self.bag.pk, "is_active": False})
        delete = self.call("delete-product", self.later, {"product_id": self.bag.pk})
        self.assertEqual([hide.status_code, delete.status_code], [409, 409])
        self.assertTrue(Product.objects.get(pk=self.bag.pk).is_active)


class EndedSaleTests(Fixture):
    def test_every_write_is_refused(self) -> None:
        calls = {
            "bulk-update": {"mutations": [{"product_id": self.other.pk, "stock": 50}]},
            "duplicate-from": {"previous_sale_id": self.live.pk},
            "archive-product": {"product_id": self.other.pk, "is_active": False},
            "delete-product": {"product_id": self.other.pk},
            "assign-image": {"product_id": self.other.pk},
            "bulk-upload-images": {},
        }
        for name, data in calls.items():
            res = self.call(name, self.over, data)
            self.assertEqual(res.status_code, 409, f"{name}: {res.status_code}")
            self.assertIn("lecture seule", res.data["detail"])
        self.assertEqual(self.stock(self.other), 4)
        self.assertTrue(Product.objects.get(pk=self.other.pk).is_active)

    def test_pages_redirect_to_the_sale(self) -> None:
        detail = reverse("flash_sales:detail", args=[self.over.pk])
        for url in (
            reverse("products:create", args=[self.over.pk]),
            reverse("products:edit", args=[self.over.pk, self.other.pk]),
            reverse("products:quick_publish", args=[self.over.pk]),
        ):
            self.assertRedirects(self.client.get(url), detail, fetch_redirect_response=False)

    def test_time_alone_ends_a_sale(self) -> None:
        FlashSale.objects.filter(pk=self.over.pk).update(status=FlashSaleStatus.LIVE)
        self.assertEqual(self.update(self.over, self.other, stock=50).status_code, 409)

    def test_detail_offers_to_duplicate(self) -> None:
        for status in (FlashSaleStatus.CLOSED, FlashSaleStatus.LIVE):
            FlashSale.objects.filter(pk=self.over.pk).update(status=status)
            html = self.client.get(reverse("flash_sales:detail", args=[self.over.pk])).content.decode()
            self.assertIn("Dupliquer dans une nouvelle vente", html)
            self.assertIn(reverse("flash_sales:clone", args=[self.over.pk]), html)
            self.assertNotIn(reverse("products:create", args=[self.over.pk]), html)


class UpcomingAndLiveScreensTests(Fixture):
    def test_upcoming_sale_stays_free(self) -> None:
        self.assertEqual(self.update(self.later, self.other, promo_price="6000", stock=1).status_code, 200)
        self.assertEqual(self.stock(self.other), 1)

    def test_live_detail_offers_to_raise_stock_but_not_to_add(self) -> None:
        html = self.client.get(reverse("flash_sales:detail", args=[self.live.pk])).content.decode()
        self.assertIn("Augmenter le stock", html)
        self.assertIn(reverse("products:quick_publish", args=[self.live.pk]), html)
        self.assertNotIn(reverse("products:create", args=[self.live.pk]), html)
