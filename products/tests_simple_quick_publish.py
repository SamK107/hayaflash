"""Lot E / D2 : publication rapide en mode simple."""

from __future__ import annotations

from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.services.suspension import suspend_shop
from orders.services.create_order import create_order
from products.models import FlashSaleProduct, Product
from products.services.crud import attach_product_to_sale, create_product
from products.testing_simple import SimpleProductBase

ON = override_settings(HAYAFLASH_SIMPLE_PRODUCT=True)


class QuickBase(SimpleProductBase):
    def setUp(self) -> None:
        super().setUp()
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)

    def publish(self, *mutations, sale=None):
        url = reverse("flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": (sale or self.sale).pk})
        return self.api.post(url, {"mutations": list(mutations)}, format="json")

    def new(self, name="", price=5000, stock=1, choices=None, **extra):
        product = {"name": name, "price": price, "stock": stock, "unit": "piece"}
        if choices is not None:
            product["choices"] = choices
        return {"product_new": product, **extra}

    def paid_price(self, product):
        order = create_order(
            {
                "flash_sale_id": self.sale.pk,
                "customer_name": "Fanta",
                "customer_phone": "+22370000001",
                "client_request_id": f"lot-e-{self.sale.pk}-{product.pk}",
                "items": [{"product_id": product.pk, "quantity": 1}],
                "delivery": {"address_text": "ACI, Bamako", "geo_method": "manual"},
            }
        )
        return order.items.get().price_snapshot


@ON
class BulkUpdateChoicesTests(QuickBase):
    def test_server_composes_name_and_details(self):
        response = self.publish(
            self.new(choices={"type": "Chaussures", "for_whom": "Femme", "color": "Noir",
                              "sizes": ["38"], "state": "Neuf"}),
            self.new(choices={"type": "Autre"}),
        )
        self.assertEqual(response.status_code, 200, response.data)
        first, second = Product.objects.order_by("pk")
        self.assertEqual(first.name, "Chaussures femme · Noir")
        self.assertEqual(first.description, "Taille : 38 · Neuf")
        self.assertEqual(first.characteristics["couleur"], "Noir")
        self.assertEqual(second.name, "Article 2")

    def test_written_name_is_not_overwritten(self):
        self.publish(self.new(name="Mes belles", choices={"type": "Chaussures"}))
        self.assertEqual(Product.objects.get().name, "Mes belles")

    def test_value_outside_list_refused_and_nothing_written(self):
        response = self.publish(
            self.new(choices={"type": "Chaussures"}),
            self.new(choices={"type": "Robe"}),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["errors"][0]["code"], "choices")
        self.assertEqual(response.data["errors"][0]["index"], 1)
        self.assertEqual(Product.objects.count(), 0)

    def test_type_required(self):
        response = self.publish(self.new(choices={"type": ""}))
        self.assertEqual(response.data["errors"][0]["error"], "Choisis le type d'article.")

    def test_advanced_line_without_choices_still_needs_a_name(self):
        response = self.publish(self.new())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Product.objects.count(), 0)
        self.assertEqual(self.publish(self.new(name="Sac")).status_code, 200)

    def test_new_without_old_price(self):
        self.publish(self.new(name="A", price=5000, promo_price=None))
        product = Product.objects.get()
        self.assertEqual(product.price, Decimal("5000"))
        self.assertEqual(self.paid_price_live(product), Decimal("5000"))

    def test_new_with_old_price(self):
        self.publish(self.new(name="A", price=7000, promo_price=5000))
        product = Product.objects.get()
        self.assertEqual(product.price, Decimal("7000"))
        self.assertEqual(self.paid_price_live(product), Decimal("5000"))

    def paid_price_live(self, product):
        from datetime import timedelta

        from django.utils import timezone

        self.sale.status = "live"
        self.sale.start_time = timezone.now() - timedelta(minutes=5)
        self.sale.end_time = timezone.now() + timedelta(hours=1)
        self.sale.save(update_fields=["status", "start_time", "end_time"])
        return self.paid_price(product)

    def test_existing_prices(self):
        for promo, paid in ((5000, 5000), (None, 7000), (8000, 8000)):
            with self.subTest(promo=promo):
                product = create_product(owner=self.seller, name=f"P{promo}", price=7000, stock=5)
                sale = self.make_sale(title=f"S{promo}")
                self.sale = sale
                response = self.publish({"product_id": product.pk, "promo_price": promo}, sale=sale)
                if response.data.get("errors"):  # prix au-dessus du catalogue : alerte Distrib
                    self.fail(response.data)
                product.refresh_from_db()
                self.assertEqual(product.price, Decimal("7000"))
                self.assertEqual(self.paid_price_live(product), Decimal(paid))

    def test_live_sale_price_still_frozen(self):
        sale = self.make_sale(live=True, title="Live")
        product = create_product(owner=self.seller, name="P", price=7000, stock=5)
        attach_product_to_sale(flash_sale=sale, product=product)
        response = self.publish({"product_id": product.pk, "promo_price": 5000}, sale=sale)
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(FlashSaleProduct.objects.get().promo_price)

    def test_suspended_shop_refused(self):
        suspend_shop(self.seller, actor=None, reason="Test")
        self.client.force_login(self.user)
        url = reverse("flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": self.sale.pk})
        response = self.client.post(
            url, {"mutations": [self.new(choices={"type": "Chaussures"})]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Product.objects.count(), 0)


class BulkUpdateSwitchOffTests(QuickBase):
    def test_choices_ignored_and_name_required(self):
        response = self.publish(self.new(choices={"type": "Chaussures"}))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Product.objects.count(), 0)
        response = self.publish(self.new(name="Sac", choices={"type": "Robe"}))
        self.assertEqual(response.status_code, 200)
        product = Product.objects.get()
        self.assertEqual((product.name, product.characteristics), ("Sac", {}))


class QuickScreenTests(QuickBase):
    def url(self):
        return reverse("products:quick_publish", args=[self.sale.pk])

    @ON
    def test_simple_mode_by_default(self):
        html = self.client.get(self.url()).content.decode()
        for text in (
            'id="qp-simple-config"', "Mode avancé", "Mode simple", "Ancien prix (facultatif)",
            "En vente", "Quantité", "L'ancien prix sera barré. La cliente paie le prix.",
        ):
            self.assertIn(text, html)
        self.assertIn('data-simple="1"', html)
        self.assertNotRegex(html, r"\son[a-z]+=")

    @ON
    def test_admin_support_page_stays_advanced(self):
        staff = type(self.user).objects.create_user(phone="+22300000799", password="x", display_name="S", is_staff=True)
        self.client.force_login(staff)
        html = self.client.get(
            reverse("products:admin_quick_publish", args=[self.seller.pk, self.sale.pk])
        ).content.decode()
        self.assertNotIn("qp-simple-config", html)
        self.assertNotIn("Mode avancé", html)

    def test_switch_off_current_grid(self):
        html = self.client.get(self.url()).content.decode()
        for marker in ("qp-simple-config", "Mode avancé", "Ancien prix", "data-simple", "hf-simple"):
            self.assertNotIn(marker, html)
