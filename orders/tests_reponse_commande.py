"""Réponse de POST /api/v1/orders/ : autres ventes de la boutique, et garde-fou.

Une boutique avec deux ventes en cours recevait un 500 **après** l'enregistrement de la
commande : la réponse contenait des objets ``FlashSale``. Les assertions portent sur le
JSON réellement rendu.
"""

from __future__ import annotations

from datetime import timedelta
from unittest import mock
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APIClient

from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order
from orders.tests import LiveFlashSaleProductFixture, _valid_delivery


class _Base(LiveFlashSaleProductFixture):
    def _autre_vente(self, title: str) -> FlashSale:
        now = timezone.now()
        return FlashSale.objects.create(
            owner=self.sale.owner, title=title, status=FlashSaleStatus.LIVE,
            start_time=now - timedelta(minutes=5), end_time=now + timedelta(hours=1),
        )

    def _commander(self):
        return APIClient().post(
            "/api/v1/orders/",
            {
                "flash_sale_id": self.sale.pk,
                "product_id": self.product.pk,
                "name": "Client",
                "phone": "+22370000021",
                "quantity": 1,
                "client_request_id": str(uuid4()),
                "delivery": _valid_delivery(),
            },
            format="json",
        )


class AutresVentesTests(_Base):
    def test_deux_ventes_en_cours_la_commande_repond_201(self):
        autre = self._autre_vente("Deuxième vente")
        response = self._commander()
        self.assertEqual(response.status_code, 201, response.content)
        others = response.json()["referral"]["other_sales"]
        self.assertEqual([sale["title"] for sale in others], ["Deuxième vente"])
        self.assertTrue(others[0]["url"].endswith(f"/f/{autre.public_slug}/"), others[0])
        self.assertEqual(set(others[0]), {"title", "url"})

    def test_vente_fermee_tot_puis_vente_annulee_sur_le_meme_creneau_absentes(self):
        fermee = self._autre_vente("Fermée plus tôt")
        fermee.close_sale()
        # Annulée tant qu'elle était à venir (seul cas permis), puis son créneau arrive.
        annulee = self._autre_vente("Annulée")
        creneau = {"start_time": annulee.start_time, "end_time": annulee.end_time}
        annulee.status = FlashSaleStatus.SCHEDULED
        annulee.start_time, annulee.end_time = (
            timezone.now() + timedelta(days=1), timezone.now() + timedelta(days=1, hours=1))
        annulee.save()
        annulee.cancel_sale()
        FlashSale.objects.filter(pk=annulee.pk).update(**creneau)
        response = self._commander()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["referral"]["other_sales"], [])


class GardeFouTests(_Base):
    def _verifier_201_et_journal(self, **patch):
        with mock.patch("orders.api.build_referral_loop_context", **patch):
            with self.assertLogs("orders.api", level="ERROR") as logs:
                response = self._commander()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["referral"], {"available": False})
        self.assertEqual(Order.service_objects.count(), 1)
        self.assertIn(str(response.json()["id"]), logs.output[0])

    def test_bloc_en_erreur(self):
        self._verifier_201_et_journal(side_effect=RuntimeError("panne"))

    def test_bloc_non_convertible_en_json(self):
        self._verifier_201_et_journal(return_value={"available": True, "x": object()})
