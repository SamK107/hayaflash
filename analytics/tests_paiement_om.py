"""SPEC_04 §13 : « Paiement par Orange Money sur … » sous le bouton Commander
(numéro du grossiste, lecture seule)."""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from distrib.models import ImportedProduct, ResellerInvite
from distrib.tests_catalog import make_wholesale
from distrib.tests_models import make_distributor, make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from products.models import FlashSaleProduct, Product

LINE = "Paiement par Orange Money sur"


class OrangeMoneyLineTests(TestCase):
    def setUp(self):
        cache.clear()
        self.seller = make_seller("+22370000001")
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            title="Vente OM",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.LIVE,
            owner=self.seller,
        )

    def _product(self, name):
        product = Product.objects.create(
            owner=self.seller, name=name, price=Decimal("4500"),
            stock_available=5, stock_initial=5,
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=product)
        return product

    def _import(self, product, number, distributor_phone="+22371000001"):
        d = make_distributor(phone=distributor_phone, orange_money_number=number)
        wp = make_wholesale(d)
        invite = ResellerInvite.objects.create(
            distributor=d, display_name="Awa", phone="+22370000001",
            status=ResellerInvite.Status.ACCEPTED, seller=self.seller,
        )
        ImportedProduct.objects.create(
            wholesale_product=wp, invite=invite, product=product, allocated_qty=5
        )

    def _page(self):
        return self.client.get(f"/f/{self.sale.public_slug}/").content.decode()

    def test_number_shown_for_imported_product_only(self):
        imported = self._product("Robe importee")
        self._product("Sac maison")
        self._import(imported, "76 12 34 56")
        html = self._page()
        self.assertEqual(html.count(LINE), 1)
        self.assertIn(f"{LINE} 76 12 34 56", html)

    def test_nothing_shown_for_non_imported_product(self):
        self._product("Sac maison")
        self.assertNotIn(LINE, self._page())

    def test_nothing_shown_when_distributor_number_is_empty(self):
        self._import(self._product("Robe importee"), "")
        self.assertNotIn(LINE, self._page())

    def test_mixed_sale_shows_the_number_of_each_source(self):
        """Deux grossistes + boutique sur une meme vente : chaque produit, son numero."""
        self.seller.payment_phone = "+22376999999"
        self.seller.save(update_fields=["payment_phone"])
        from_a = self._product("Robe A")
        from_b = self._product("Robe B")
        from_c = self._product("Robe sans numero")
        own = self._product("Sac maison")
        self._import(from_a, "76 11 11 11", "+22371000001")
        self._import(from_b, "76 22 22 22", "+22371000002")
        self._import(from_c, "", "+22371000003")

        cards = self._cards(self._page())

        expected = {
            from_a.pk: f"{LINE} 76 11 11 11",
            from_b.pk: f"{LINE} 76 22 22 22",
            from_c.pk: None,  # jamais de repli sur le numero de la boutique
            own.pk: "Paiement sur le numéro +22376999999",
        }
        for pk, line in expected.items():
            with self.subTest(product=pk):
                found = re.findall(r"Paiement (?:par Orange Money sur|sur le numéro) [^<]+", cards[pk])
                self.assertEqual(found, [line] if line else [])

    @staticmethod
    def _cards(html):
        """Bloc « Commander » de chaque produit, jusqu'au bloc suivant."""
        parts = re.split(r'id="order-cta-(\d+)"', html)
        # Le dernier bloc s'arrete avant le pied de page : rien d'autre n'affiche ces libelles.
        return {int(pk): block for pk, block in zip(parts[1::2], parts[2::2])}
