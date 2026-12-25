"""Migrations accounts 0010/0011 : origine de la boutique, reprise depuis le parrainage."""

from __future__ import annotations

from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

FROM = ("accounts", "0009_sellerprofile_trust_level")
TO = ("accounts", "0011_backfill_signup_origin")


def _migrate(accounts_target):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    partners_latest = executor.loader.graph.leaf_nodes("partners")
    targets = [accounts_target, *partners_latest]
    executor.migrate(targets)
    executor.loader.build_graph()
    return executor.loader.project_state(targets).apps


class SignupOriginMigrationTests(TransactionTestCase):
    def setUp(self):
        apps = _migrate(FROM)
        User = apps.get_model("accounts", "User")
        SellerProfile = apps.get_model("accounts", "SellerProfile")
        Partner = apps.get_model("partners", "Partner")
        Referral = apps.get_model("partners", "Referral")

        partner = Partner.objects.create(
            name="Awa", phone="+22360000001", code="AWA2026",
            contract_start=date(2026, 1, 1), contract_end=date(2027, 1, 1),
        )
        self.ids = {}
        for n, source in enumerate(("link", "code", "manual", None)):
            user = User.objects.create(phone=f"+2237000020{n}", display_name=f"V{n}", password="x")
            seller = SellerProfile.objects.create(
                user=user, business_name=f"Boutique {n}", public_slug=f"origine-{n}", seller_code=f"ORI{n:03d}"
            )
            self.ids[source] = seller.pk
            if source:
                Referral.objects.create(partner=partner, seller=seller, source=source)

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_forward_backfills_from_referrals_only(self):
        apps = _migrate(TO)
        rows = dict(apps.get_model("accounts", "SellerProfile").objects.values_list("pk", "signup_origin"))
        self.assertEqual(rows[self.ids["link"]], "partner_link")
        self.assertEqual(rows[self.ids["code"]], "partner_code")
        self.assertEqual(rows[self.ids["manual"]], "unknown")
        self.assertEqual(rows[self.ids[None]], "unknown")
        handled = apps.get_model("accounts", "SellerProfile").objects.values_list("handled_at", flat=True)
        self.assertEqual(set(handled), {None})

    def test_reverse_keeps_the_shops(self):
        _migrate(TO)
        apps = _migrate(FROM)
        self.assertEqual(apps.get_model("accounts", "SellerProfile").objects.count(), 4)

    def test_database_default_protects_a_code_rollback(self):
        """Ancien code + schéma à jour : une insertion sans la colonne reste possible."""
        apps = _migrate(TO)
        user = apps.get_model("accounts", "User").objects.create(
            phone="+22370000299", display_name="Ancien", password="x"
        )
        old = _migrate_state(FROM).get_model("accounts", "SellerProfile")
        seller = old.objects.create(user_id=user.pk, public_slug="ancien-code", seller_code="ORI999")
        row = apps.get_model("accounts", "SellerProfile").objects.get(pk=seller.pk)
        self.assertEqual(row.signup_origin, "unknown")


def _migrate_state(accounts_target):
    """Modèles historiques d'un état donné, sans toucher au schéma."""
    executor = MigrationExecutor(connection)
    return executor.loader.project_state([accounts_target, *executor.loader.graph.leaf_nodes("partners")]).apps
