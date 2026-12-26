"""Lot A : commission vente par vente, boutiques maison (docs/specs/LOT_A_SPEC.md)."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.forms.models import model_to_dict
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.models import User
from distrib.admin import DistribSettlementAdminForm
from distrib.forms import DistributorCreateForm
from distrib.management.commands import lister_commission_lot_a as inventory
from distrib.models import DistribSettlement, DistribStatement, Distributor
from distrib.services import ceilings, commission, receipts, statements
from distrib.services import settlement as svc
from distrib.tests_models import make_distributor
from distrib.tests_money import MoneyBase, aware
from products.models import Product

S = DistribSettlement.Status
DAY = date(2026, 12, 26)


class SwitchTests(SimpleTestCase):
    def test_switches_are_off_by_default(self):
        self.assertFalse(settings.DISTRIB_COMMISSION_V2_ENABLED)
        self.assertFalse(settings.DISTRIB_CLIENT_NOTE_ENABLED)

    def test_real_defaults_in_base_settings(self):
        """`test.py` force les deux a False : on importe `base.py` seul, sans variable ni `.env`."""
        names = ("DISTRIB_COMMISSION_V2_ENABLED", "DISTRIB_CLIENT_NOTE_ENABLED")
        env = {key: value for key, value in os.environ.items() if key not in names}
        env["ENVIRONMENT"] = "dev"
        code = (
            "import dotenv; dotenv.load_dotenv = lambda *a, **k: False\n"
            "import config.settings.base as base\n"
            f"print(*[getattr(base, name) for name in {names!r}])"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True, check=True
        )
        self.assertEqual(result.stdout.split(), ["False", "False"])


class SmallSaleFieldsTests(TestCase):
    def test_new_distributor_has_small_threshold_defaults(self):
        d = make_distributor()
        d.refresh_from_db()
        self.assertEqual((d.commission_small_threshold, d.commission_min_small), (Decimal("3000"), Decimal("100")))
        self.assertIsNone(d.pilot_until)

    def test_database_fills_the_two_columns_when_they_are_omitted(self):
        """Retour a l'image precedente : son INSERT ignore les deux colonnes (`db_default`)."""
        source = make_distributor()
        user = User.objects.create_user(phone="+22371000009", password="x", display_name="Ancien")
        skipped = {"id", "user_id", "commission_small_threshold", "commission_min_small"}
        quote = connection.ops.quote_name
        table = quote(Distributor._meta.db_table)
        columns = ", ".join(quote(f.column) for f in Distributor._meta.concrete_fields if f.column not in skipped)
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {table} ({quote('user_id')}, {columns}) "
                f"SELECT %s, {columns} FROM {table} WHERE {quote('id')} = %s",
                [user.pk, source.pk],
            )
        d = Distributor.objects.get(user=user)
        self.assertEqual((d.commission_small_threshold, d.commission_min_small), (Decimal("3000"), Decimal("100")))


class HouseShopMixin:
    def make_house(self):
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])


@override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
class ScaleTests(TestCase):
    def setUp(self):
        self.d = make_distributor()

    def amount(self, sale, **kwargs):
        return commission.commission_for(self.d, sale, DAY, **kwargs)[0]

    def test_below_threshold_uses_small_minimum(self):
        self.assertEqual(self.amount(1000), Decimal("100"))

    def test_2999_and_3000(self):
        self.assertEqual(self.amount(2999), Decimal("180"))
        self.assertEqual(self.amount(3000), Decimal("250"))

    def test_maximum_1500_unchanged(self):
        self.assertEqual(self.amount(40000), Decimal("1500"))

    def test_threshold_and_small_minimum_are_per_distributor(self):
        self.d.commission_small_threshold = Decimal("5000")
        self.d.commission_min_small = Decimal("150")
        self.assertEqual(self.amount(4000), Decimal("240"))
        self.assertEqual(self.amount(1000), Decimal("150"))

    def test_house_shop_owes_nothing(self):
        self.assertEqual(commission.commission_for(self.d, 40000, DAY, house_shop=True), (Decimal("0"), False))


@override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
class SettledLineTests(HouseShopMixin, MoneyBase):
    def assert_free(self, order):
        line = self.line(order)
        self.assertEqual(
            (line.status, line.commission_amount, line.commission_billable), (S.PAID_CONFIRMED, Decimal("0"), False)
        )

    def test_house_shop_is_zero_and_not_billable_on_every_path(self):
        self.make_house()
        staff = User.objects.create_user(phone="+22379000009", password="x", display_name="Equipe", is_staff=True)
        paths = {
            "distributor": lambda line: svc.distributor_confirm(line, self.d.user),
            "auto": lambda line: svc.auto_confirm_due(now=timezone.now() + timedelta(days=10)),
            "customer": lambda line: receipts.customer_confirm(line.receipt_token),
            "staff": lambda line: svc.staff_correct(line, staff, new_status=S.PAID_CONFIRMED, reason="Vérifié"),
        }
        for name, confirm in paths.items():
            with self.subTest(path=name):
                order = self.place()
                if name == "auto":
                    self.set_order_status(order, "confirmed")
                confirm(self.line(order))
                self.assert_free(order)
        self.assertEqual(ceilings.commission_outstanding(self.d), Decimal("0"))

    def test_reseller_2999_and_3000_end_to_end(self):
        for promo, expected in ((2999, Decimal("180")), (3000, Decimal("250"))):
            with self.subTest(promo=promo):
                line = self.confirmed(timezone.now(), promo=Decimal(promo))
                self.assertEqual((line.commission_amount, line.commission_billable), (expected, True))

    def test_recorded_pilot_until_is_still_honoured(self):
        self.d.pilot_until = timezone.localdate() + timedelta(days=5)
        self.d.save()
        line = self.confirmed(timezone.now())
        self.assertEqual((line.commission_amount, line.commission_billable), (Decimal("288"), False))
        self.assertEqual(ceilings.commission_outstanding(self.d), Decimal("0"))
        self.d.pilot_until = timezone.localdate() - timedelta(days=1)
        self.d.save()
        self.assertTrue(self.confirmed(timezone.now()).commission_billable)

    def test_existing_settled_lines_are_not_recalculated(self):
        self.make_house()
        with override_settings(DISTRIB_COMMISSION_V2_ENABLED=False):
            line = self.confirmed(timezone.now())
        svc.reconcile()
        svc.auto_confirm_due(now=timezone.now() + timedelta(days=10))
        line.refresh_from_db()
        self.assertEqual((line.commission_amount, line.commission_billable), (Decimal("288"), True))


class SwitchOffTests(HouseShopMixin, MoneyBase):
    def test_switch_off_keeps_current_rule(self):
        self.assertEqual(commission.commission_for(self.d, 1000, DAY)[0], Decimal("250"))
        self.assertEqual(commission.commission_for(self.d, 1000, DAY, house_shop=True)[0], Decimal("250"))
        self.make_house()
        line = self.confirmed(timezone.now())
        self.assertEqual((line.commission_amount, line.commission_billable), (Decimal("288"), True))


@override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
class CeilingAndStatementTests(HouseShopMixin, MoneyBase):
    """Plafonds et relevés inchangés (spec §1.5, §8 point 3)."""

    def setUp(self):
        super().setUp()
        self.d.credit_ceiling = Decimal("500")
        self.d.save()

    def block_with_second_reseller(self):
        _, imported, sale = self.second_reseller()
        for _i in range(2):
            self.confirmed(timezone.now(), imported=imported, sale=sale)

    def test_ceilings_ignore_house_lines_only(self):
        self.make_house()
        for _i in range(3):
            self.confirmed(timezone.now())
        self.assertEqual(ceilings.commission_outstanding(self.d), Decimal("0"))
        self.assertEqual(ceilings.commission_level(self.d), "ok")
        self.block_with_second_reseller()
        self.assertEqual(ceilings.commission_level(self.d), "blocked")

    def test_blocked_commission_still_blocks_house_shop(self):
        self.make_house()
        self.block_with_second_reseller()
        self.assertEqual(
            ceilings.allocation_block_reason(self.d, self.invite), ceilings.COMMISSION_BLOCK_MESSAGE
        )

    def test_statement_amount_unchanged_for_house_shop(self):
        self.make_house()
        for day in (20, 21):
            self.confirmed(aware(2026, 10, day, 10, 0))
        statements.close_weekly_statements(now=aware(2026, 10, 26, 10, 0))
        statement = DistribStatement.objects.get(invite=self.invite)
        self.assertEqual((statement.amount, statement.line_count), (Decimal("3600"), 2))


class PilotFormMixin:
    def payload(self, **over):
        data = {
            "business_name": "Gros Kati",
            "display_name": "Moussa Traoré",
            "calling_code": "223",
            "phone": "73 00 00 01",
            "orange_money_number": "",
            "commission_rate": "6",
            "pilot_until": "",
        }
        data.update(over)
        return data

    def post(self, **over):
        staff = User.objects.create_user(phone="+22379000008", password="x", display_name="Equipe", is_staff=True)
        self.client.force_login(staff)
        response = self.client.post("/distrib/pilotage/grossistes/nouveau/", self.payload(**over))
        self.assertEqual(response.status_code, 200)
        return Distributor.objects.get(business_name="Gros Kati")


@override_settings(DISTRIB_ENABLED=True, DISTRIB_COMMISSION_V2_ENABLED=True)
class PilotPeriodTests(PilotFormMixin, TestCase):
    def test_pilot_until_empty_by_default(self):
        field = DistributorCreateForm().fields["pilot_until"]
        self.assertIsNone(field.initial)
        self.assertNotIn("essai", field.help_text)
        self.assertEqual(field.label, "Commission offerte jusqu'au (période déjà promise)")
        self.assertIsNone(self.post().pilot_until)

    def test_entered_date_is_saved(self):
        self.assertEqual(str(self.post(pilot_until="2027-01-31").pilot_until), "2027-01-31")


@override_settings(DISTRIB_ENABLED=True)
class PilotPeriodSwitchOffTests(TestCase):
    def test_pilot_until_keeps_60_days_when_off(self):
        field = DistributorCreateForm().fields["pilot_until"]
        self.assertEqual(field.initial, timezone.localdate() + timedelta(days=60))
        self.assertIn("essai", field.help_text)


PAGE, FRAGMENT = "/distrib/commandes/", "/distrib/commandes/direct/"


@override_settings(DISTRIB_ENABLED=True, DISTRIB_COMMISSION_V2_ENABLED=True)
class ScreenTests(HouseShopMixin, MoneyBase):
    def cards(self):
        self.client.force_login(self.d.user)
        for url in (PAGE, FRAGMENT):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            yield response

    def test_house_shop_card_says_no_commission(self):
        self.make_house()
        self.confirmed(timezone.now())
        for response in self.cards():
            self.assertContains(response, "Aucune commission")
            self.assertNotContains(response, "période d'essai")

    def test_legacy_billed_house_line_still_shows_amount(self):
        with override_settings(DISTRIB_COMMISSION_V2_ENABLED=False):
            self.confirmed(timezone.now())
        self.make_house()
        for response in self.cards():
            self.assertContains(response, "commission 288 FCFA")
            self.assertNotContains(response, "Aucune commission")

    def test_promised_period_still_labelled(self):
        self.d.pilot_until = timezone.localdate() + timedelta(days=5)
        self.d.save()
        self.confirmed(timezone.now())
        for response in self.cards():
            self.assertContains(response, "Commission offerte (période d'essai)")

    def test_statements_hides_expired_promise(self):
        self.client.force_login(self.d.user)
        for delta, shown in ((-1, False), (0, True), (5, True)):
            with self.subTest(delta=delta):
                self.d.pilot_until = timezone.localdate() + timedelta(days=delta)
                self.d.save()
                response = self.client.get("/distrib/releves/")
                check = self.assertContains if shown else self.assertNotContains
                check(response, "période d'essai")

    def test_home_and_pilotage_outstanding_exclude_house(self):
        self.make_house()
        self.confirmed(timezone.now())
        staff = User.objects.create_user(phone="+22379000007", password="x", display_name="Equipe", is_staff=True)
        self.client.force_login(self.d.user)
        self.assertEqual(self.client.get("/distrib/").context["summary"]["outstanding"], Decimal("0"))
        self.assertEqual(self.client.get("/distrib/releves/").context["outstanding"], Decimal("0"))
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/distrib/pilotage/").context["totals"]["outstanding"], Decimal("0"))


@override_settings(DISTRIB_ENABLED=True)
class ScreenSwitchOffTests(HouseShopMixin, MoneyBase):
    def test_current_texts_when_switch_off(self):
        self.d.pilot_until = timezone.localdate() - timedelta(days=1)
        self.d.save()
        self.make_house()
        line = self.confirmed(timezone.now())
        DistribSettlement.objects.filter(pk=line.pk).update(commission_billable=False)
        self.client.force_login(self.d.user)
        self.assertContains(self.client.get(PAGE), "Commission offerte (période d'essai)")
        self.assertContains(self.client.get("/distrib/releves/"), "jusqu'au")


@override_settings(DISTRIB_ENABLED=True, DISTRIB_COMMISSION_V2_ENABLED=True)
class AdminTests(HouseShopMixin, MoneyBase):
    def line_and_form(self, *, house_before_sale=True, **over):
        if house_before_sale:
            self.make_house()
        line = self.confirmed(timezone.now())
        self.make_house()
        data = {key: "" if value is None else value for key, value in model_to_dict(line).items()}
        data.update(over)
        return line, DistribSettlementAdminForm(data=data, instance=line)

    def test_admin_refuses_new_commission_on_house_line(self):
        _, form = self.line_and_form(commission_amount=250)
        self.assertFalse(form.is_valid())
        self.assertIn("commission_amount", form.errors)

    def test_admin_refuses_to_make_a_house_commission_billable(self):
        line, _ = self.line_and_form()
        DistribSettlement.objects.filter(pk=line.pk).update(commission_amount=288)
        line.refresh_from_db()
        data = {key: "" if value is None else value for key, value in model_to_dict(line).items()}
        form = DistribSettlementAdminForm(data={**data, "commission_billable": True}, instance=line)
        self.assertFalse(form.is_valid())
        self.assertIn("commission_amount", form.errors)

    def test_admin_refuses_moving_a_billable_line_to_a_house_product(self):
        line = self.confirmed(timezone.now())  # 288 facturable, boutique ordinaire
        _, imported, _ = self.second_reseller()
        owner = imported.product.owner
        owner.is_house_shop = True
        owner.save(update_fields=["is_house_shop"])
        data = {key: "" if value is None else value for key, value in model_to_dict(line).items()}
        data["imported_product"] = imported.pk
        form = DistribSettlementAdminForm(data=data, instance=line)
        self.assertFalse(form.is_valid())
        self.assertIn("commission_amount", form.errors)

    def test_admin_allows_editing_legacy_house_line(self):
        with override_settings(DISTRIB_COMMISSION_V2_ENABLED=False):
            line, form = self.line_and_form(house_before_sale=False, conflict_flag=True)
        self.assertEqual(line.commission_amount, Decimal("288"))
        self.assertTrue(form.is_valid(), form.errors)

    def test_admin_guard_is_off_with_the_switch(self):
        with override_settings(DISTRIB_COMMISSION_V2_ENABLED=False):
            _, form = self.line_and_form(commission_amount=250)
            self.assertTrue(form.is_valid(), form.errors)

    def test_admin_lists_house_column_and_threshold_fields(self):
        self.make_house()
        line = self.confirmed(timezone.now())
        admin_user = User.objects.create_user(
            phone="+22379000006", password="x", display_name="Admin", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin_user)
        self.assertContains(self.client.get("/admin/distrib/distribsettlement/"), "Boutique maison")
        self.assertEqual(self.client.get(f"/admin/distrib/distribsettlement/{line.pk}/change/").status_code, 200)
        response = self.client.get(f"/admin/distrib/distributor/{self.d.pk}/change/")
        self.assertContains(response, "Seuil des petites ventes (FCFA)")
        self.assertContains(response, "Commission minimum des petites ventes (FCFA)")
        with override_settings(DISTRIB_COMMISSION_V2_ENABLED=False):
            self.assertNotContains(self.client.get("/admin/distrib/distribsettlement/"), "Boutique maison")


class InventoryTests(HouseShopMixin, MoneyBase):
    """Inventaire avant activation (spec §5), interrupteur coupé."""

    def test_lists_recorded_pilot_dates(self):
        today = timezone.localdate()
        current = make_distributor(phone="+22371000003", name="En cours", pilot_until=today)
        past = make_distributor(phone="+22371000004", name="Passé", pilot_until=today - timedelta(days=1))
        rows = {row["id"]: (row["date"], row["state"]) for row in inventory.pilot_dates()}
        self.assertEqual(
            rows,
            {current.pk: (today, "en cours"), past.pk: (today - timedelta(days=1), "passée")},
        )

    def test_lists_house_and_small_sale_lines(self):
        ordinary = self.confirmed(timezone.now())  # 4 800 F, hors maison : non concernée
        small = self.confirmed(timezone.now(), promo=Decimal("1000"))
        _, imported, sale = self.second_reseller()
        imported.product.owner.is_house_shop = True
        imported.product.owner.save(update_fields=["is_house_shop"])
        house = self.confirmed(timezone.now(), imported=imported, sale=sale)
        rows = {row["line"]: row for row in inventory.concerned_settled_lines()}
        self.assertEqual(set(rows), {small.pk, house.pk})
        self.assertNotIn(ordinary.pk, rows)
        self.assertEqual((rows[small.pk]["recorded"], rows[small.pk]["new_amount"]), (Decimal("250"), Decimal("100")))
        self.assertEqual((rows[house.pk]["recorded"], rows[house.pk]["new_amount"]), (Decimal("288"), Decimal("0")))

    def test_command_writes_nothing_and_prints_no_phone(self):
        self.d.pilot_until = timezone.localdate() - timedelta(days=3)
        self.d.save()
        self.make_house()
        self.confirmed(timezone.now())
        before = list(DistribSettlement.objects.values())
        out = StringIO()
        with CaptureQueriesContext(connection) as ctx:
            call_command("lister_commission_lot_a", stdout=out)
        self.assertTrue(all(query["sql"].startswith("SELECT") for query in ctx.captured_queries))
        self.assertEqual(list(DistribSettlement.objects.values()), before)
        text = out.getvalue()
        self.assertIn(self.seller.seller_code, text)
        for secret in ("+223", "Cliente", "76000001"):
            self.assertNotIn(secret, text)


class OrphanProductMixin:
    """`Product.owner` est nullable et effacable dans l'admin."""

    def orphan(self):
        Product.objects.filter(pk=self.imported.product_id).update(owner=None)


@override_settings(DISTRIB_ENABLED=True)
class OrphanProductTests(OrphanProductMixin, MoneyBase):
    def check(self):
        line = self.confirmed(timezone.now())
        open_order = self.place()
        self.orphan()
        self.client.force_login(self.d.user)
        for url in (PAGE, FRAGMENT):
            response = self.client.get(url)
            self.assertContains(response, "commission 288 FCFA")
        svc.distributor_confirm(self.line(open_order), self.d.user)
        self.assertEqual(self.line(open_order).commission_amount, Decimal("288"))
        rows = inventory.concerned_settled_lines()
        out = StringIO()
        call_command("lister_commission_lot_a", stdout=out)
        admin_user = User.objects.create_user(
            phone="+22379000005", password="x", display_name="Admin", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin_user)
        self.assertEqual(self.client.get("/admin/distrib/distribsettlement/").status_code, 200)
        self.assertNotIn(line.pk, [row["line"] for row in rows])

    def test_switch_off(self):
        self.check()

    @override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
    def test_switch_on(self):
        self.check()

    def test_inventory_lists_an_orphan_small_sale(self):
        line = self.confirmed(timezone.now(), promo=Decimal("1000"))
        self.orphan()
        out = StringIO()
        call_command("lister_commission_lot_a", stdout=out)
        self.assertIn(f"ligne {line.pk} · ", out.getvalue())
        self.assertIn("boutique inconnue", out.getvalue())


@override_settings(DISTRIB_ENABLED=True)
class ZeroCommissionCardTests(MoneyBase):
    def setUp(self):
        super().setUp()
        self.d.commission_rate = 0
        self.d.commission_min = 0
        self.d.commission_min_small = 0
        self.d.save()
        line = self.confirmed(timezone.now())
        self.assertEqual((line.commission_amount, line.commission_billable), (Decimal("0"), True))
        self.client.force_login(self.d.user)

    @override_settings(DISTRIB_COMMISSION_V2_ENABLED=True)
    def test_zero_amount_says_no_commission(self):
        for url in (PAGE, FRAGMENT):
            response = self.client.get(url)
            self.assertContains(response, "Aucune commission")
            self.assertNotContains(response, "commission 0 FCFA")

    def test_switch_off_display_unchanged(self):
        response = self.client.get(PAGE)
        self.assertContains(response, "commission 0 FCFA")
        self.assertNotContains(response, "Aucune commission")
