"""Plan BUSINESS : defini, mais NON SOUSCRIPTIBLE tant que D6 n'est pas levee (SPEC_05 § 2.3)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile, User
from subscriptions.models import (
    Plan,
    PlanConfig,
    SellerPriceOverride,
    Subscription,
    SubscriptionPayment,
)
from subscriptions.services import plans
from subscriptions.services.payment import create_orange_payment

D6_MESSAGE = "D6 n'est pas levée : voir SPEC_05 § 2.3. BUSINESS ne doit pas être souscriptible."


def _seller(phone: str) -> SellerProfile:
    user = User.objects.create_user(phone=phone, password="x", display_name="V")
    return SellerProfile.objects.create(user=user, business_name="Boutique " + phone[-3:])


class _Base(TestCase):
    def setUp(self) -> None:
        cache.clear()
        plans.invalidate_plan_cache()
        self.addCleanup(plans.invalidate_plan_cache)

    def force_active(self) -> None:
        """Contourne clean() : comme une écriture directe en base."""
        self.assertEqual(PlanConfig.objects.filter(plan="business").update(is_active=True), 1)
        plans.invalidate_plan_cache()


class BusinessLockGuardTests(_Base):
    """Ce test doit échouer si quelqu'un rend BUSINESS souscriptible sans lever D6."""

    def test_business_cannot_become_purchasable(self) -> None:
        self.assertIs(plans.BUSINESS_OPEN, False, D6_MESSAGE)
        self.assertNotIn(Plan.BUSINESS, plans.PAID_PLANS, D6_MESSAGE)
        self.force_active()
        self.assertFalse(plans.is_plan_active("business"), D6_MESSAGE)
        for feature in plans.PLAN_FEATURES:
            with self.subTest(feature=feature):
                self.assertFalse(plans.plan_has_feature("business", feature), D6_MESSAGE)
        self.assertNotIn("business", [o["plan"] for o in plans.plan_offers()], D6_MESSAGE)

    def test_checkout_redirects_and_creates_nothing(self) -> None:
        self.force_active()
        seller = _seller("+22370001101")
        self.client.force_login(seller.user)
        url = reverse("subscriptions:checkout", args=["business"])
        for method in ("get", "post"):
            with self.subTest(method=method):
                resp = getattr(self.client, method)(url, {"phone": "70000000"})
                self.assertRedirects(resp, reverse("subscriptions:subscription"), msg_prefix=D6_MESSAGE)
        self.assertEqual(SubscriptionPayment.objects.count(), 0, D6_MESSAGE)

    def test_create_payment_refused_before_calling_orange(self) -> None:
        self.force_active()
        seller = _seller("+22370001102")
        with patch("subscriptions.services.orange_money.initiate_payment") as initiate:
            with self.assertRaises(ValueError, msg=D6_MESSAGE):
                create_orange_payment(
                    seller=seller, plan="business", phone="70000000", request=RequestFactory().get("/")
                )
        initiate.assert_not_called()
        self.assertEqual(SubscriptionPayment.objects.count(), 0, D6_MESSAGE)

    def test_not_shown_to_seller(self) -> None:
        self.force_active()
        self.client.force_login(_seller("+22370001103").user)
        for name in ("subscriptions:subscription", "seller_settings", "seller_home", "flash_sales:list"):
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                # Séparateur de milliers : espace, insécable (00A0) ou fine insécable (202F).
                for text in ("Plan Business", "10000 FCFA", *(f"10{sep}000" for sep in (" ", chr(0xA0), chr(0x202F)))):
                    self.assertNotIn(text, html, D6_MESSAGE)


class BusinessDefinitionTests(_Base):
    def test_seeded_row_and_other_rows_unchanged(self) -> None:
        rows = {
            r.plan: (int(r.price), r.monthly_sales_limit, r.duration_days, r.is_active)
            for r in PlanConfig.objects.all()
        }
        self.assertEqual(rows["business"], (10000, None, 31, False))
        self.assertEqual(PlanConfig.objects.get(plan="business").features, [])
        self.assertEqual(rows["free"][:2], (0, 3))
        self.assertEqual(rows["medium"][:2], (2000, 10))
        self.assertEqual(rows["pro"][:2], (5000, None))

    def test_fallback_keeps_business_inactive(self) -> None:
        PlanConfig.objects.filter(plan="business").delete()
        plans.invalidate_plan_cache()
        with self.assertLogs("subscriptions.services.plans", level="ERROR"):
            self.assertEqual(plans.get_official_price("business"), 10000)
            self.assertFalse(plans.is_plan_active("business"))
        with patch.object(plans, "_load_from_db", side_effect=RuntimeError("base illisible")):
            plans.invalidate_plan_cache()
            with self.assertLogs("subscriptions.services.plans", level="ERROR"):
                self.assertFalse(plans.is_plan_active("business"))
                self.assertTrue(plans.is_plan_active("pro"))
                self.assertEqual(plans.get_official_price("pro"), 5000)

    def test_admin_cannot_activate_business_config(self) -> None:
        row = PlanConfig.objects.get(plan="business")
        row.full_clean()
        row.is_active = True
        with self.assertRaisesMessage(ValidationError, "D6"):
            row.full_clean()

    def test_admin_cannot_assign_business_subscription(self) -> None:
        sub = Subscription(seller=_seller("+22370001104"), plan="business")
        with self.assertRaisesMessage(ValidationError, "D6"):
            sub.full_clean()

    def test_special_price_stays_medium_and_pro(self) -> None:
        self.assertNotIn("business", dict(SellerPriceOverride._meta.get_field("plan").choices))


class BusinessRightsTests(_Base):
    def _sub(self, phone: str, *, days: int = 30) -> Subscription:
        return Subscription.objects.create(
            seller=_seller(phone), plan="business", expires_at=timezone.now() + timedelta(days=days)
        )

    def test_closed_business_subscription_has_no_right(self) -> None:
        sub = self._sub("+22370001105")
        self.assertFalse(sub.has_stats or sub.has_advanced_stats or sub.is_paid or sub.is_pro)

    def test_opened_business_has_exactly_pro_rights(self) -> None:
        with patch.object(plans, "BUSINESS_OPEN", True):
            for feature in plans.PLAN_FEATURES:
                with self.subTest(feature=feature):
                    self.assertEqual(
                        plans.plan_has_feature("business", feature), plans.plan_has_feature("pro", feature)
                    )
            sub = self._sub("+22370001106")
            self.assertTrue(sub.has_stats and sub.has_advanced_stats and sub.is_paid and sub.is_pro)
            expired = self._sub("+22370001107", days=-1)
            self.assertFalse(expired.has_stats or expired.is_paid or expired.is_pro)

    def test_pro_pages_keep_their_wording(self) -> None:
        seller = _seller("+22370001108")
        Subscription.objects.create(seller=seller, plan=Plan.PRO, expires_at=timezone.now() + timedelta(days=30))
        self.client.force_login(seller.user)
        page = self.client.get(reverse("subscriptions:subscription"))
        self.assertContains(page, "Vous êtes sur le plan Pro")
        self.assertContains(page, reverse("subscriptions:checkout", args=["pro"]))
        self.assertContains(self.client.get(reverse("seller_settings")), "Plan Pro")


class SeedBusinessMigrationTests(TransactionTestCase):
    """0012 : insère la seule ligne BUSINESS, sans toucher aux autres ; réversible."""

    BEFORE = [("subscriptions", "0011_plan_business_choices")]
    AFTER = [("subscriptions", "0012_seed_plan_business")]

    def setUp(self) -> None:
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def _migrate(self, target) -> None:
        executor = MigrationExecutor(connection)
        executor.migrate(target)
        # Modele tel qu'il est a cette migration : les colonnes ajoutees depuis n'existent pas.
        state = MigrationExecutor(connection).loader.project_state(target)
        self.PlanConfig = state.apps.get_model("subscriptions", "PlanConfig")

    def _others(self):
        return list(
            self.PlanConfig.objects.exclude(plan="business")
            .order_by("plan")
            .values_list("plan", "price", "monthly_sales_limit", "duration_days", "is_active", "features", "updated_at")
        )

    def test_reverse_and_forward_touch_only_business(self) -> None:
        self._migrate(self.AFTER)
        # La base de test transactionnelle peut avoir été vidée : repartir de lignes connues.
        self.PlanConfig.objects.all().delete()
        for plan, price, limit in (("free", 0, 3), ("medium", 2000, 10), ("pro", 5000, None)):
            self.PlanConfig.objects.create(plan=plan, price=price, monthly_sales_limit=limit)
        before = self._others()

        self._migrate(self.BEFORE)
        self.assertFalse(self.PlanConfig.objects.filter(plan="business").exists())
        self.assertEqual(self._others(), before)

        self._migrate(self.AFTER)
        row = self.PlanConfig.objects.get(plan="business")
        self.assertEqual((int(row.price), row.monthly_sales_limit, row.is_active), (10000, None, False))
        self.assertEqual(self._others(), before)

    def test_existing_business_row_is_not_overwritten(self) -> None:
        self._migrate(self.BEFORE)
        self.PlanConfig.objects.create(plan="business", price=12000, is_active=False)
        self._migrate(self.AFTER)
        self.assertEqual(int(self.PlanConfig.objects.get(plan="business").price), 12000)
