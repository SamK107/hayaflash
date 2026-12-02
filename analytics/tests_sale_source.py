"""F12 : source declaree d'une commande publique (collecte seule, SPEC_05 § 8)."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import unquote
from uuid import uuid4

from django.core.cache import cache
from django.db import DatabaseError
from django.test import RequestFactory, SimpleTestCase
from django.urls import reverse

from analytics.tests import ViralGrowthFixture
from delivery.models import Delivery
from delivery.tests import DeliveryTestFixture
from orders.models import Order


class SourceHelpersTests(SimpleTestCase):
    def test_normalize(self) -> None:
        from analytics.services.sale_source import normalize_sale_source

        for raw, expected in [
            ("wa", "wa"), ("qr", "qr"), ("marche", "marche"), (None, "direct"), ("", "direct"),
            ("partenaire", "direct"), ("WA", "direct"), (["wa"], "direct"), ({"x": 1}, "direct"),
            (3, "direct"), ("w" * 5000, "direct"),
        ]:
            with self.subTest(raw=str(raw)[:20]):
                self.assertEqual(normalize_sale_source(raw), expected)

    def test_with_sale_source_keeps_query_and_fragment(self) -> None:
        from analytics.services.sale_source import with_sale_source

        self.assertEqual(with_sale_source("https://x/f/a/#p-3", "marche"), "https://x/f/a/?s=marche#p-3")
        self.assertEqual(
            with_sale_source("/order/?flash_sale_id=1&product_id=2&ref=ab", "wa"),
            "/order/?flash_sale_id=1&product_id=2&ref=ab&s=wa",
        )
        self.assertEqual(with_sale_source("/f/a/?s=qr", "wa"), "/f/a/?s=wa")


class OrderSourceRecordingTests(DeliveryTestFixture):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()

    def _post(self, **extra):
        cache.clear()
        body = self._order_body(client_request_id=extra.pop("client_request_id", str(uuid4())), quantity=1, **extra)
        return self.api.post("/api/v1/orders/", body, format="json")

    def _sources(self):
        from analytics.models import OrderSource

        return list(OrderSource.objects.order_by("pk").values_list("order_id", "source"))

    def test_declared_source_is_recorded(self) -> None:
        resp = self._post(s="qr")
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(self._sources(), [(resp.data["id"], "qr")])

    def test_absent_or_forged_source_is_direct(self) -> None:
        for extra in ({}, {"s": {"x": 1}}, {"s": "partenaire"}):
            with self.subTest(extra=extra):
                resp = self._post(phone=f"+1555999{len(self._sources()):04d}", **extra)
                self.assertEqual(resp.status_code, 201, resp.content)
                self.assertEqual(self._sources()[-1], (resp.data["id"], "direct"))

    def test_replay_keeps_the_first_source(self) -> None:
        request_id = str(uuid4())
        first = self._post(client_request_id=request_id, s="wa")
        second = self._post(client_request_id=request_id, s="qr")
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(self._sources(), [(first.data["id"], "wa")])

    def test_order_never_fails_because_of_source(self) -> None:
        with patch("analytics.models.OrderSource.objects.get_or_create", side_effect=DatabaseError("panne")):
            with self.assertLogs("analytics.services.sale_source", level="ERROR"):
                resp = self._post(s="wa")
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertTrue(Order.service_objects.filter(pk=resp.data["id"]).exists())
        self.assertTrue(Delivery.objects.filter(order_id=resp.data["id"]).exists())
        self.assertEqual(self._sources(), [])

    def test_refused_order_records_nothing(self) -> None:
        resp = self.api.post(
            "/api/v1/orders/", self._order_body(quantity=999, s="wa"), format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self._sources(), [])

    def test_no_personal_field_in_model(self) -> None:
        from analytics.models import OrderSource

        self.assertEqual({f.name for f in OrderSource._meta.get_fields()}, {"id", "order", "source", "created_at"})


class SaleLinkTaggingTests(ViralGrowthFixture):
    """Liens marques : WhatsApp (wa), QR (qr), Marche (marche). Jamais canonical ni boutique."""

    def setUp(self) -> None:
        super().setUp()
        self.path = f"/f/{self.sale.public_slug}/"

    def test_qr_code_url(self) -> None:
        from analytics.services.qrcode import generate_flash_sale_qr_b64

        with patch("qrcode.QRCode.add_data", autospec=True) as add_data:
            with patch("qrcode.QRCode.make"), patch("qrcode.QRCode.make_image"):
                generate_flash_sale_qr_b64(self.sale, RequestFactory().get("/"))
        self.assertTrue(add_data.call_args.args[1].endswith(self.path + "?s=qr"))

    def test_order_share_urls_tag_only_the_whatsapp_message(self) -> None:
        from analytics.services.share_links import build_order_share_urls

        urls = build_order_share_urls(RequestFactory().get("/"), flash_sale=self.sale, product=self.product)
        self.assertIn("&s=wa", urls["whatsapp_message"])
        self.assertIn("&s=wa", unquote(urls["whatsapp_url"]))
        for key in ("order_url", "flash_sale_url", "seller_url"):
            with self.subTest(key=key):
                self.assertNotIn("s=wa", urls[key])

    def test_sale_page_whatsapp_tagged_but_not_canonical(self) -> None:
        from analytics.services.public_pages import resolve_flash_sale_public_page

        context = resolve_flash_sale_public_page(RequestFactory().get(self.path), self.sale.public_slug)
        for key in ("whatsapp_mobile_url", "whatsapp_desktop_url"):
            with self.subTest(key=key):
                self.assertIn(self.path + "?s=wa", unquote(context[key]))
        self.assertIn("s%253Dwa", context["whatsapp_url"])  # redirection tracee : message encode deux fois
        self.assertNotIn("s=wa", context["flash_sale_url"])
        html = self.client.get(self.path).content.decode()
        for marker in ('rel="canonical"', 'property="og:url"'):
            start = html.index(marker)
            self.assertNotIn("s=wa", html[start : html.index(">", start)])

    def test_after_order_share_links(self) -> None:
        from analytics.services.public_pages import build_referral_loop_context

        loop = build_referral_loop_context(
            RequestFactory().get("/"), flash_sale_id=self.sale.pk, product_id=self.product.pk
        )
        for key in ("whatsapp_url", "whatsapp_invite_url"):
            with self.subTest(key=key):
                self.assertIn("&s=wa", unquote(loop[key]))

    def test_notify_message(self) -> None:
        from flash_sales.views import _public_sale_url_builder

        build = _public_sale_url_builder(RequestFactory().get("/"))
        self.assertEqual(build(self.sale), f"http://testserver{self.path}?s=wa")

    def test_market_links(self) -> None:
        import re

        cache.clear()
        html = self.client.get(reverse("flash_sale_calendar")).content.decode()
        links = re.findall(r'href="(/f/[^"]*)"', html)
        self.assertTrue(links)
        for link in links:
            with self.subTest(link=link):
                self.assertRegex(link, r"^/f/[^?#]+/\?s=marche(#p-\d+)?$")

    def test_seller_shop_page_not_tagged(self) -> None:
        html = self.client.get(reverse("public_seller", args=[self.seller.public_slug])).content.decode()
        self.assertIn(f'href="{self.path}"', html)

    def test_browser_scripts_send_the_source(self) -> None:
        from django.conf import settings

        for name in ("hf-public.js", "hf-components.js"):
            with self.subTest(script=name):
                text = (settings.BASE_DIR / "static" / "js" / name).read_text(encoding="utf-8")
                self.assertIn("URLSearchParams(window.location.search).get('s')", text)
