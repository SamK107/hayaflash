"""Le prix conseille par le grossiste est fige sur la ligne de commande au moment de la vente."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from distrib.models import WholesaleProduct
from distrib.tests_allocation import Base
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import OrderItem
from orders.services.create_order import create_order
from products.services.crud import attach_product_to_sale, create_product


@override_settings(DISTRIB_ENABLED=True)
class AdvisedPriceSnapshotTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.imported = self.do_import(quantity=5)
        seller = self.invite.seller
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=seller, title="Vente", start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1), status=FlashSaleStatus.LIVE,
        )
        attach_product_to_sale(flash_sale=self.sale, product=self.imported.product)
        self.own = create_product(owner=seller, name="Sac", price=Decimal("2000"), stock=5)
        attach_product_to_sale(flash_sale=self.sale, product=self.own)

    def order(self, product, n: int = 1) -> OrderItem:
        order = create_order(
            {
                "flash_sale_id": self.sale.pk, "customer_name": "Cliente",
                "customer_phone": f"+2237600{n:04d}", "client_request_id": f"adv-{n}",
                "items": [{"product_id": product.pk, "quantity": 1}],
                "delivery": {"address_text": "Hamdallaye ACI, Bamako", "geo_method": "manual"},
            }
        )
        return order.items.get()

    def test_advised_price_is_frozen_on_the_line(self) -> None:
        item = self.order(self.imported.product)
        self.assertEqual(item.advised_price_snapshot, self.wp.min_retail_price)
        WholesaleProduct.objects.filter(pk=self.wp.pk).update(min_retail_price=Decimal("9000"))
        item.refresh_from_db()
        self.assertEqual(item.advised_price_snapshot, Decimal("4500"))

    def test_a_product_of_the_shop_has_none(self) -> None:
        self.assertIsNone(self.order(self.own).advised_price_snapshot)

    @override_settings(DISTRIB_ENABLED=False)
    def test_nothing_is_read_when_the_module_is_off(self) -> None:
        self.assertIsNone(self.order(self.imported.product).advised_price_snapshot)

    def test_a_wholesaler_failure_never_blocks_the_order(self) -> None:
        with mock.patch("distrib.models.ImportedProduct.objects.filter", side_effect=RuntimeError("boom")):
            item = self.order(self.own, n=2)
        self.assertIsNone(item.advised_price_snapshot)
