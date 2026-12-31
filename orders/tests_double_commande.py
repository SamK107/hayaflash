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
    def _envois(self, form: str, steps: list, **champs) -> list[dict]:
        return self._executer(form, steps, **champs)["sent"]

    def _executer(self, form: str, steps: list, **champs) -> dict:
        scenario = {
            "form": form,
            "saleId": self.sale.pk,
            "productId": self.product.pk,
            "name": "Acheteuse",
            "phone": "+22370030001",
            "address": "Quartier du fleuve, Bamako",
            "steps": steps,
            **champs,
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

    def test_nouvel_onglet_une_seule_commande(self):
        for form in FORMS:
            with self.subTest(form=form):
                bodies = self._envois(form, [{"tap": "lost"}, {"newTab": True}, {"tap": "ok"}])
                self.assertEqual(self._recus_par_le_serveur(bodies), 1)

    def test_quantite_changee_apres_reponse_perdue_une_seule_commande(self):
        # Le stock qui baisse ou le tiroir rouvert remettent la quantité à 1.
        for form in FORMS:
            with self.subTest(form=form):
                bodies = self._envois(
                    form, [{"set": {"qty": 2}}, {"tap": "lost"}, {"set": {"qty": 1}}, {"tap": "ok"}]
                )
                self.assertEqual(self._recus_par_le_serveur(bodies), 1)

    def test_numero_ecrit_autrement_une_seule_commande(self):
        first = self._envois("drawer", [{"tap": "lost"}], phone="70 03 00 01")[0]
        both = self._envois(
            "drawer",
            [{"tap": "lost"}, {"set": {"customerPhone": "+22370030001"}}, {"tap": "ok"}],
            phone="70 03 00 01",
        )
        self.assertEqual(first["phone"], "70 03 00 01")
        self.assertEqual(both[0]["client_request_id"], both[1]["client_request_id"])

    def test_rejeu_d_une_commande_annulee_en_cree_une_nouvelle(self):
        annulee = {"status": "cancelled", "already_exists": True}
        for form in FORMS:
            with self.subTest(form=form):
                first, second = self._envois(form, [{"tap": "ok", "data": annulee}])
                self.assertNotEqual(first["client_request_id"], second["client_request_id"])

    def test_la_cliente_est_prevenue_si_la_commande_recue_a_une_autre_quantite(self):
        recue = {"status": "pending", "already_exists": True, "quantity": 2}
        for form in FORMS:
            with self.subTest(form=form):
                result = self._executer(form, [{"tap": "ok", "data": recue}])
                self.assertIn("commande de 2", result["notice"])
                self.assertEqual(len(result["sent"]), 1)

    def test_le_serveur_rend_la_quantite_au_rejeu(self):
        body = self._envois("drawer", [{"set": {"qty": 2}}, {"tap": "ok"}])[0]
        client = APIClient()
        client.post("/api/v1/orders/", body, format="json")
        replay = client.post("/api/v1/orders/", body, format="json").json()
        self.assertEqual((replay["already_exists"], replay["quantity"]), (True, 2))

    def test_succes_illisible_garde_l_identifiant(self):
        for form in FORMS:
            with self.subTest(form=form):
                first, second = self._envois(form, [{"tap": "truncated"}, {"tap": "ok"}])
                self.assertEqual(first["client_request_id"], second["client_request_id"])
