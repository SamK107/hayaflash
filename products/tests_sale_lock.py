"""F-192 : vente en cours = ajout permis, prix figes, stock en hausse, pas de retrait d'un
produit commande ; vente terminee = lecture seule.

Tous les refus sont verifies par les adresses directes (vues et API), pas par les boutons.
"""

from __future__ import annotations

import io
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from assist.services import create_products
from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order, OrderStatus
from orders.services.create_order import create_order
from products.models import FlashSaleProduct, Product, StockMovement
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
    def test_adding_a_photo_is_allowed_and_touches_neither_price_nor_stock(self) -> None:
        def state():
            product = Product.objects.get(pk=self.bag.pk)
            link = FlashSaleProduct.objects.get(flash_sale=self.live, product=product)
            return (product.price, product.stock_available, product.stock_initial, link.promo_price,
                    StockMovement.objects.filter(product=product).count())

        before = state()
        png = io.BytesIO()
        Image.new("RGB", (40, 40), (10, 120, 10)).save(png, format="PNG")
        photo = SimpleUploadedFile("sac__dos.png", png.getvalue(), content_type="image/png")
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            res = self.api.post(
                reverse("flashsaleproduct-add-image", kwargs={"flash_sale_pk": self.live.pk}),
                {"product_id": self.bag.pk, "file": photo}, format="multipart")
            self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Product.objects.get(pk=self.bag.pk).media.count(), 1)
        self.assertEqual(state(), before)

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

    def order_bag(self) -> None:
        create_order(
            {
                "flash_sale_id": self.live.pk, "customer_name": "Cliente",
                "customer_phone": "+22376000001", "client_request_id": "lock-1",
                "items": [{"product_id": self.bag.pk, "quantity": 1}],
                "delivery": {"address_text": "Hamdallaye ACI, Bamako", "geo_method": "manual"},
            }
        )

    def archive(self, sale: FlashSale = None):
        return self.call("archive-product", sale or self.live, {"product_id": self.bag.pk, "is_active": False})

    def test_an_ordered_product_cannot_be_removed(self) -> None:
        self.order_bag()
        hide_line = self.update(self.live, self.bag, promo_price="4000", is_active=False)
        self.assertEqual(hide_line.status_code, 400, hide_line.data)
        self.assertIn("déjà été commandé", hide_line.data["errors"][0]["error"])
        for res in (self.archive(), self.archive(self.later)):
            self.assertEqual(res.status_code, 409)
            self.assertIn("déjà été commandé", res.data["detail"])
        self.assertEqual(self.call("delete-product", self.live, {"product_id": self.bag.pk}).status_code, 409)
        self.assertTrue(Product.objects.get(pk=self.bag.pk).is_active)
        self.assertTrue(FlashSaleProduct.objects.get(flash_sale=self.live).is_active)

    def test_a_product_without_order_can_be_hidden(self) -> None:
        res = self.update(self.live, self.bag, promo_price="4000", is_active=False)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(FlashSaleProduct.objects.get(flash_sale=self.live).is_active)
        self.assertEqual(self.archive().status_code, 200)
        self.assertFalse(Product.objects.get(pk=self.bag.pk).is_active)

    def test_a_cancelled_order_does_not_block_hiding(self) -> None:
        self.order_bag()
        Order.service_objects.update(status=OrderStatus.CANCELLED)
        self.assertEqual(self.archive().status_code, 200)

    def test_a_product_of_a_live_sale_cannot_be_deleted(self) -> None:
        res = self.call("delete-product", self.later, {"product_id": self.bag.pk})
        self.assertEqual(res.status_code, 409)
        self.assertIn("Masque-le", res.data["detail"])
        self.assertTrue(Product.objects.filter(pk=self.bag.pk).exists())

    def linked(self) -> set:
        return set(FlashSaleProduct.objects.filter(flash_sale=self.live).values_list("product__name", flat=True))

    def test_products_can_be_added_during_the_live(self) -> None:
        existing = self.update(self.live, self.other, promo_price="6500")
        new = self.call("bulk-update", self.live, {"mutations": [{"product_new": {"name": "Pagne", "price": "100", "stock": 1}}]})
        self.assertEqual([existing.status_code, new.status_code], [200, 200], (existing.data, new.data))
        self.assertEqual(self.linked(), {"Sac", "Robe", "Pagne"})
        # Une fois ajoute, son prix est fige comme les autres.
        self.assertEqual(self.update(self.live, self.other, promo_price="100").status_code, 400)

    def test_a_previous_sale_can_be_taken_over_during_the_live(self) -> None:
        res = self.call("duplicate-from", self.live, {"previous_sale_id": self.over.pk})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.linked(), {"Sac", "Robe"})

    def test_add_page_works_during_the_live(self) -> None:
        url = reverse("products:create", args=[self.live.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        data = {"name": "Pagne", "price": "100", "stock_initial": "1", "unit": "piece", "display_order": "0"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.linked(), {"Sac", "Pagne"})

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


class EndedSaleTests(Fixture):
    def test_every_write_is_refused(self) -> None:
        calls = {
            "bulk-update": {"mutations": [{"product_id": self.other.pk, "stock": 50}]},
            "duplicate-from": {"previous_sale_id": self.live.pk},
            "archive-product": {"product_id": self.other.pk, "is_active": False},
            "delete-product": {"product_id": self.other.pk},
            "assign-image": {"product_id": self.other.pk},
            # L'ancien envoi groupe (bulk-upload-images) est retire (410) :
            # ses remplacants doivent eux aussi refuser une vente terminee.
            "add-image": {"product_id": self.other.pk},
            "preview-images": {"filenames": []},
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

    def test_live_detail_offers_to_raise_stock_and_to_add(self) -> None:
        html = self.client.get(reverse("flash_sales:detail", args=[self.live.pk])).content.decode()
        self.assertIn("Augmenter le stock", html)
        self.assertIn(reverse("products:quick_publish", args=[self.live.pk]), html)
        self.assertIn(reverse("products:create", args=[self.live.pk]), html)


class OneRuleForEveryEntryTests(Fixture):
    """F-201 : vendeur, API et saisie assistee de l'equipe suivent la meme regle d'ajout."""

    def setUp(self) -> None:
        super().setUp()
        self.staff = make_seller("+22370000009", "Equipe").user
        self.staff.is_staff = True
        self.staff.save(update_fields=["is_staff"])

    def entries(self, sale: FlashSale) -> dict:
        """True = l'entree accepte l'ajout d'un produit a cette vente."""
        seller_page = self.client.get(reverse("products:create", args=[sale.pk])).status_code == 200
        api = self.call("bulk-update", sale, {"mutations": [{"product_new": {"name": "Pagne", "price": "100", "stock": 1}}]})
        self.client.force_login(self.staff)
        assist_page = self.client.get(reverse("assist:products", args=[self.seller.pk, sale.pk])).status_code == 200
        self.client.force_login(self.seller.user)
        try:
            create_products(request=None, seller=self.seller, sale=sale, rows=[], photos=[], whatsapp_ref="WA")
            assist_service = True
        except ValidationError:
            assist_service = False
        return {"vendeur": seller_page, "api": api.status_code == 200, "equipe": assist_page, "service equipe": assist_service}

    def assert_all(self, sale: FlashSale, allowed: bool) -> None:
        self.assertEqual(set(self.entries(sale).values()), {allowed}, self.entries(sale))

    def test_upcoming_and_live_accept_additions(self) -> None:
        self.assert_all(self.later, True)
        self.assert_all(self.live, True)

    def test_every_ended_state_refuses_additions(self) -> None:
        for status in (FlashSaleStatus.CLOSED, FlashSaleStatus.COMPLETED, FlashSaleStatus.CANCELLED, FlashSaleStatus.EXECUTING):
            FlashSale.objects.filter(pk=self.over.pk).update(status=status)
            self.over.refresh_from_db()
            self.assert_all(self.over, False)
        # Fin depassee mais statut pas encore bascule.
        FlashSale.objects.filter(pk=self.over.pk).update(status=FlashSaleStatus.LIVE)
        self.over.refresh_from_db()
        self.assert_all(self.over, False)
