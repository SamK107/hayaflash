"""F-247 : réappuyer sur « Commander » après une réponse perdue ne double pas la commande.

Le vrai JavaScript des deux formulaires est exécuté par Node
(``orders/js_tests/order_retry_harness.js``), puis les requêtes qu'il a émises
sont rejouées sur le vrai ``POST /api/v1/orders/``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import skipIf

from rest_framework.test import APIClient

from orders.models import Order
from orders.tests import LiveFlashSaleProductFixture

HARNESS = Path(__file__).resolve().parent / "js_tests" / "order_retry_harness.js"
NODE = shutil.which("node")
FORMS = ("drawer", "page")


# En CI (Node présent sur les runners), une absence de Node doit échouer, pas passer.
@skipIf(NODE is None and not os.environ.get("CI"), "Node absent : test JavaScript ignoré en local")
class DoubleCommandeTests(LiveFlashSaleProductFixture):
    def _envois(self, form: str, steps: list) -> list[dict]:
        scenario = {
            "form": form,
            "saleId": self.sale.pk,
            "productId": self.product.pk,
            "name": "Acheteuse",
            "phone": "+22370030001",
            "address": "Quartier du fleuve, Bamako",
            "steps": steps,
        }
        done = subprocess.run(
            [NODE, str(HARNESS), json.dumps(scenario)],
            capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def _recus_par_le_serveur(self, bodies: list[dict]) -> int:
        before = Order.service_objects.count()
        client = APIClient()
        for body in bodies:
            response = client.post("/api/v1/orders/", body, format="json")
            self.assertIn(response.status_code, (200, 201), response.content)
        return Order.service_objects.count() - before

    def test_reponse_perdue_puis_reappui_une_seule_commande(self):
        for form in FORMS:
            for failure in ("lost", "unreadable"):
                with self.subTest(form=form, failure=failure):
                    bodies = self._envois(form, [{"tap": failure}, {"tap": "ok"}])
                    self.assertEqual(len(bodies), 2)
                    self.assertEqual(self._recus_par_le_serveur(bodies), 1)

    def test_stock_debite_une_seule_fois(self):
        self.product.refresh_from_db()
        before = self.product.stock_available
        self._recus_par_le_serveur(self._envois("drawer", [{"tap": "lost"}, {"tap": "ok"}]))
        self.product.refresh_from_db()
        self.assertEqual(before - self.product.stock_available, 1)

    def test_reappui_apres_rechargement_de_la_page(self):
        for form in FORMS:
            with self.subTest(form=form):
                first, second = self._envois(form, [{"tap": "lost"}, {"reload": True}, {"tap": "ok"}])
                self.assertEqual(first["client_request_id"], second["client_request_id"])

    def test_commande_identique_apres_un_succes_est_une_nouvelle_commande(self):
        for form in FORMS:
            with self.subTest(form=form):
                first, second = self._envois(form, [{"tap": "ok"}, {"reload": True}, {"tap": "ok"}])
                self.assertNotEqual(first["client_request_id"], second["client_request_id"])

    def test_quantite_modifiee_est_une_nouvelle_commande(self):
        for form in FORMS:
            with self.subTest(form=form):
                first, second = self._envois(
                    form, [{"tap": "lost"}, {"set": {"qty": 2}}, {"tap": "ok"}]
                )
                self.assertNotEqual(first["client_request_id"], second["client_request_id"])
