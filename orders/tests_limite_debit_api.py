"""Limite de débit de POST /api/v1/orders/ : 120 par minute et par IP (CGNAT).

L'API héritait des limites DRF générales (« anon » 30/min, « user » 100/min), que les
réglages de test désactivent : le 31ᵉ acheteur d'une même IP mobile recevait un 429.
"""

from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from core.throttling import OrderSubmitRateThrottle
from orders.api import api_v1_orders_create
from orders.services import client_order


class ReglageTests(SimpleTestCase):
    def test_seule_la_limite_des_commandes_s_applique(self):
        # Déclarée sur la vue : les limites générales des réglages ne s'ajoutent pas.
        self.assertEqual(api_v1_orders_create.cls.throttle_classes, [OrderSubmitRateThrottle])
        self.assertEqual(
            OrderSubmitRateThrottle().num_requests, client_order.ORDER_SUBMIT_RATE_MAX_PER_WINDOW
        )
        self.assertEqual(OrderSubmitRateThrottle().duration, 60)


class ProtectionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _post(self, ip="196.200.3.3"):
        return APIClient().post("/api/v1/orders/", {}, format="json", REMOTE_ADDR=ip)

    def test_la_121e_requete_d_une_ip_est_refusee_par_drf(self):
        # Limite applicative écartée : le 429 ne peut venir que de la limite DRF.
        with mock.patch.object(client_order, "ORDER_SUBMIT_RATE_MAX_PER_WINDOW", 10**6):
            codes = {self._post().status_code for _ in range(120)}
            refused = self._post()
            other_ip = self._post(ip="196.200.3.4")
        self.assertEqual(codes, {400})
        self.assertEqual(refused.status_code, 429)
        self.assertIn("detail", refused.json())
        self.assertEqual(other_ip.status_code, 400)
