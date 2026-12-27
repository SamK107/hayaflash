"""Ligne de produits sous l'accroche (spec lot F § 5 et § 8.4)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from flash_sales.services.product_line import PLURALS, format_line, product_line, product_lines
from flash_sales.tests_rules import RulesBase, _future_day
from products.services.crud import attach_product_to_sale, create_product
from products.services.naming import OTHER_TYPE, default_families

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True)
ASSISTED_ONLY = override_settings(HAYAFLASH_ASSISTED_SALE=True)


class LineBase(RulesBase):
    def setUp(self):
        super().setUp()
        self.seller.business_name = "Chez Awa"
        self.seller.save()
        now = timezone.now()
        self.live = self._sale(start=now - timedelta(minutes=10), title="Trouve ta paire", status="live")
        self.later = self._sale(start=_future_day(1).replace(hour=14), title="À ne pas rater")

    def _add(self, sale, *types, **link):
        for article_type in types:
            product = create_product(
                owner=self.seller,
                name="Article",
                price=5000,
                stock=3,
                characteristics={"type": article_type} if article_type else {},
            )
            attach_product_to_sale(
                flash_sale=sale,
                product=product,
                display_order=sale.flash_sale_products.count(),
                **link,
            )


class FormatTests(RulesBase):
    def test_every_type_has_its_plural(self):
        types = {t["code"] for f in default_families() for t in f["types"]}
        self.assertEqual(types - set(PLURALS), {OTHER_TYPE})
        self.assertEqual(PLURALS["Sac"], "Sacs")
        self.assertEqual(PLURALS["Riz"], "Riz")
        self.assertEqual(PLURALS["Tapis"], "Tapis")
        self.assertEqual(PLURALS["Baskets"], "Baskets")

    def test_order_duplicates_and_five_at_most(self):
        self.assertEqual(format_line(["Robe", "Sac", "Robe"]), "Robes · Sacs")
        self.assertEqual(
            format_line(["Robe", "Sac", "Parfum", "Chaussures", "Foulard", "Jupe"]),
            "Robes · Sacs · Parfums · Chaussures · Foulards…",
        )
        self.assertEqual(format_line([None, "", OTHER_TYPE, "<script>"]), "")


@ON
class LineTests(LineBase):
    def test_active_products_in_sale_order(self):
        self._add(self.live, "Robe", OTHER_TYPE, None, "Sac")
        self._add(self.live, "Montre", is_active=False)
        self.assertEqual(product_line(self.live.pk), "Robes · Sacs")

    def test_two_queries_whatever_the_number_of_sales(self):
        self._add(self.live, "Robe")
        self._add(self.later, "Sac")
        # Les produits, puis les noms des types (admin) ; plus SAVEPOINT / RELEASE.
        with self.assertNumQueries(4):
            lines = product_lines([self.live.pk, self.later.pk])
        self.assertEqual(lines, {self.live.pk: "Robes", self.later.pk: "Sacs"})


class PageTests(LineBase):
    def setUp(self):
        super().setUp()
        self._add(self.live, "Robe", "Sac")
        self._add(self.later, "Montre")
        self.public = reverse("public_flash_sale", args=[self.live.public_slug])
        self.shop = reverse("public_seller", args=[self.seller.public_slug])
        self.calendar = reverse("flash_sale_calendar")

    def _html(self, url, **headers):
        response = self.client.get(url, **headers)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    @ON
    def test_public_page_and_link_preview(self):
        html = self._html(self.public)
        self.assertIn('<span class="hf-products">Robes · Sacs</span>', html)
        self.assertIn('<meta property="og:description" content="Robes · Sacs — Vente flash par', html)
        self.assertIn('<meta property="og:title" content="Trouve ta paire — HayaFlash">', html)

    @ON
    def test_public_page_before_the_opening(self):
        response = self.client.get(reverse("public_flash_sale", args=[self.later.public_slug]))
        self.assertEqual(response.context["page_state"], "waiting")
        html = response.content.decode()
        self.assertRegex(html, r'(?s)<h1[^>]*>À ne pas rater</h1>\s*<span class="hf-products[^"]*">Montres</span>')
        self.assertIn("css/hf-headline", html)

    @ON
    def test_ended_sale_page_is_unchanged(self):
        self.live.status = "completed"
        self.live.save()
        response = self.client.get(self.public)
        self.assertEqual(response.context["page_state"], "ended")
        self.assertNotIn('class="hf-products', response.content.decode())

    @ON
    def test_lists_and_htmx_fragment(self):
        for url, headers in ((self.calendar, {}), (self.calendar, {"HTTP_HX_REQUEST": "true"}), (self.shop, {})):
            html = self._html(url, **headers)
            self.assertIn("Robes · Sacs", html, url)
            self.assertIn("Montres", html, url)
            self.assertIn("hf-products", html)
            if not headers:
                self.assertIn("css/hf-headline", html, url)

    @ON
    def test_seller_sale_page(self):
        html = self._html(reverse("flash_sales:detail", args=[self.live.pk]))
        self.assertIn("Robes · Sacs", html)
        self.assertIn("css/hf-headline", html)

    @ON
    def test_unreadable_products_never_break_the_page(self):
        with patch(
            "flash_sales.services.product_line.FlashSaleProduct.objects.filter",
            side_effect=DatabaseError("illisible"),
        ), self.assertLogs("flash_sales.services.product_line", level="ERROR"):
            self.assertEqual(product_lines([self.live.pk]), {})

    @ON
    def test_list_queries_do_not_grow_with_sales(self):
        def count(url):
            self._html(url)  # amorce les caches
            with CaptureQueriesContext(connection) as ctx:
                self._html(url, HTTP_HX_REQUEST="true")
            return sum('"products_flashsaleproduct"' in q["sql"] for q in ctx.captured_queries)

        before = {url: count(url) for url in (self.calendar, self.shop)}
        for day in (2, 3, 4):
            self._add(self._sale(start=_future_day(day).replace(hour=14)), "Robe")
        for url, queries in before.items():
            self.assertEqual(count(url), queries, url)

    @ON
    def test_a_product_change_changes_the_page_tag(self):
        for url in (self.public, self.shop):
            etag = self.client.get(url)["ETag"]
            self._add(self.live, "Jupe")
            self.assertNotEqual(self.client.get(url)["ETag"], etag, url)
            link = self.live.flash_sale_products.order_by("display_order").last()
            etag = self.client.get(url)["ETag"]
            link.delete()
            self.assertNotEqual(self.client.get(url)["ETag"], etag, url)

    @ON
    def test_no_type_no_line_and_unchanged_description(self):
        self.live.flash_sale_products.all().delete()
        self._add(self.live, None)
        html = self._html(self.public)
        self.assertNotIn('class="hf-products"', html)
        self.assertIn('<meta property="og:description" content="Vente flash Trouve ta paire par', html)

    @ON
    def test_shop_name_is_escaped_in_preview(self):
        self.seller.business_name = '"><b>x'
        self.seller.save()
        self.assertNotIn('"><b>x', self._html(self.public))
        self.assertIn(escape('"><b>x'), self._html(self.public))

    def test_switch_off_nothing_changes(self):
        for context in (ASSISTED_ONLY, override_settings(HAYAFLASH_HEADLINES=True), override_settings()):
            with context:
                for url in (self.public, self.shop, self.calendar):
                    html = self._html(url)
                    for marker in ("hf-products", "hf-headline", "hf-wrap", "Robes · Sacs"):
                        self.assertNotIn(marker, html, (url, marker))
                self.assertIn(
                    '<meta property="og:description" content="Vente flash Trouve ta paire par',
                    self._html(self.public),
                )
