"""Lot A : la note de la cliente sur la carte de commande du grossiste (spec §2.8)."""

from __future__ import annotations

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from delivery.models import Delivery
from distrib.models import DistribSettlement
from distrib.tests_models import make_distributor
from distrib.tests_settlement import SettlementBase

PAGE, FRAGMENT = "/distrib/commandes/", "/distrib/commandes/direct/"
LABEL = "Note de la cliente :"
NOTE = "Sonnez deux fois, portail bleu"


@override_settings(DISTRIB_ENABLED=True, DISTRIB_CLIENT_NOTE_ENABLED=True)
class ClientNoteTests(SettlementBase):
    def order_with_note(self, note):
        order = self.place()
        Delivery.objects.filter(order=order).update(delivery_notes=note)
        return order

    def responses(self, user=None):
        self.client.force_login(user or self.d.user)
        for url in (PAGE, FRAGMENT):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            yield response

    def test_note_shown_to_owner(self):
        self.order_with_note(NOTE)
        for response in self.responses():
            self.assertContains(response, f"{LABEL} {NOTE}")

    def test_note_absent_when_empty_or_blank(self):
        for note in ("", "   \n "):
            with self.subTest(note=repr(note)):
                self.order_with_note(note)
                for response in self.responses():
                    self.assertNotContains(response, LABEL)

    def test_note_is_escaped(self):
        self.order_with_note("<script>alert(1)</script>")
        for response in self.responses():
            self.assertNotContains(response, "<script>alert(1)")
            self.assertContains(response, "&lt;script&gt;alert(1)")

    def test_note_invisible_to_other_distributor(self):
        self.order_with_note(NOTE)
        other = make_distributor(phone="+22371000002", name="Autre Gros")
        for response in self.responses(other.user):
            self.assertNotContains(response, NOTE)

    def test_note_hidden_when_switch_off(self):
        self.order_with_note(NOTE)
        with override_settings(DISTRIB_CLIENT_NOTE_ENABLED=False):
            for response in self.responses():
                self.assertNotContains(response, NOTE)
                self.assertNotContains(response, LABEL)

    def test_receipt_code_still_absent(self):
        order = self.order_with_note(NOTE)
        DistribSettlement.objects.filter(order=order).update(receipt_code="ZQXW")
        line = self.line(order)
        for response in self.responses():
            self.assertContains(response, NOTE)
            self.assertNotContains(response, "ZQXW")
            self.assertNotContains(response, line.receipt_token)

    @override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
    def test_no_extra_query_per_line(self):
        def counts():
            self.client.force_login(self.d.user)
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(FRAGMENT)
            return [
                sum(f'FROM "{table}"' in query["sql"] for query in ctx.captured_queries)
                for table in ("delivery_delivery", "accounts_sellerprofile")
            ]

        self.order_with_note(NOTE)
        one = counts()
        self.order_with_note(NOTE)
        self.order_with_note(NOTE)
        self.assertEqual(counts(), one)
