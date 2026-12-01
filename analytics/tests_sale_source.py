"""F12 : source declaree d'une commande publique (collecte seule, SPEC_05 § 8)."""

from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import DatabaseError
from django.test import SimpleTestCase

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
