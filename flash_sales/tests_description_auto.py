"""Description automatique d'une vente : elle suit les produits (spec lot B § 3.3, § 4.2)."""

from __future__ import annotations

from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.description import build_description, refresh_auto_description
from flash_sales.tests_rules import RulesBase, _future_day
from products.services.crud import attach_product_to_sale, create_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)


class DescriptionBase(RulesBase):
    def setUp(self):
        super().setUp()
        self.sale = self._sale(start=_future_day(5).replace(hour=10), description_auto=True)

    def _product(self, price, *, promo=None, stock=5, sale=None, is_active=True, linked=True):
        product = create_product(owner=self.seller, name="Robe", price=price, stock=stock)
        if not is_active:
            product.is_active = False
            product.save()
        link = attach_product_to_sale(
            flash_sale=sale or self.sale, product=product, promo_price=promo, is_active=linked
        )
        return product, link

    def _text(self):
        self.sale.refresh_from_db()
        return self.sale.description


class BuildDescriptionTests(DescriptionBase):
    def test_no_product_is_empty_or_zone_only(self):
        self.assertEqual(build_description(self.sale), "")
        self.sale.delivery_zone = "Kalaban Coura"
        self.assertEqual(build_description(self.sale), "Livraison à Kalaban Coura.")

    def test_sentences(self):
        cases = [
            ([(5000, None)], "1 article à 5 000 F."),
            ([(5000, None), (5000, None)], "2 articles à 5 000 F."),
            ([(5000, None), (7500, None), (12500, None)], "3 articles à partir de 5 000 F."),
            ([(8000, 6000)], "1 article à 6 000 F. En promo."),
            ([(8000, 6000), (9000, 6000)], "2 articles à 6 000 F. Tous en promo."),
            ([(8000, 6000), (9000, None)], "2 articles à partir de 6 000 F. 1 article en promo."),
            (
                [(8000, 6000), (9000, 7000), (9000, None)],
                "3 articles à partir de 6 000 F. 2 articles en promo.",
            ),
            ([(1500000, None)], "1 article à 1 500 000 F."),
        ]
        for prices, expected in cases:
            with self.subTest(expected=expected):
                sale = self._sale(start=_future_day(6))
                for price, promo in prices:
                    self._product(price, promo=promo, sale=sale)
                self.assertEqual(build_description(sale), expected)

    def test_zone_sentence_comes_last_without_double_dot(self):
        self._product(5000)
        self.sale.delivery_zone = "ACI 2000."
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F. Livraison à ACI 2000.")

    def test_inactive_products_not_counted(self):
        self._product(5000)
        self._product(9000, is_active=False)
        self._product(9000, linked=False)
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F.")

    def test_zero_stock_counted(self):
        self._product(5000, stock=0)
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F.")

    def test_no_promo_word_without_struck_price(self):
        self._product(5000)
        self.assertNotIn("promo", build_description(self.sale))
        self._product(8000, promo=6000)
        with override_settings(HAYAFLASH_PROMO_DISPLAY=False):
            self.assertEqual(build_description(self.sale), "2 articles à partir de 5 000 F.")

    def test_max_500_characters(self):
        for i in range(12):
            self._product(1_000_000 + i, promo=900_000 + i)
        self.sale.delivery_zone = "Z" * 200
        self.assertLessEqual(len(build_description(self.sale)), 500)


class RefreshTests(DescriptionBase):
    @ON
    def test_refresh_writes_the_text(self):
        self._product(5000)
        self.assertTrue(refresh_auto_description(self.sale.pk))
        self.assertEqual(self._text(), "1 article à 5 000 F.")
        self.assertFalse(refresh_auto_description(self.sale.pk))  # inchange

    def _assert_noop(self, **changes):
        self._product(5000)
        FlashSale.objects.filter(pk=self.sale.pk).update(description="Mon texte", **changes)
        self.assertFalse(refresh_auto_description(self.sale.pk))
        self.assertEqual(self._text(), "Mon texte")

    @ON
    def test_refresh_noop_manual(self):
        self._assert_noop(description_auto=False)

    @ON
    def test_refresh_noop_closed(self):
        self._assert_noop(status=FlashSaleStatus.CLOSED)

    @ON
    def test_refresh_noop_past_end(self):
        past = timezone.now() - timedelta(days=1)
        self._assert_noop(start_time=past, end_time=past + timedelta(hours=1))

    def test_refresh_noop_switch_off(self):
        self._assert_noop()

    def test_existing_sales_stay_manual(self):
        self.assertFalse(self._sale(start=_future_day(7)).description_auto)
