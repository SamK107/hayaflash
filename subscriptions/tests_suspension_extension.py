"""C12 (Q8) : a la reactivation, l'abonnement est prolonge de la duree de la suspension, une seule fois."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import SellerProfile
from accounts.services.suspension import SuspensionError, reactivate_shop, suspend_shop
from core.models import AuditLog
from subscriptions.models import Plan, Subscription
from subscriptions.services.suspension_extension import EXTENSION_ACTION, extend_after_suspension

User = get_user_model()


class ExtensionTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(phone="+22370007700", password="x-Pass-2026", display_name="Vendeuse")
        self.shop = SellerProfile.objects.create(user=user, business_name="Boutique Q8")
        self.team = User.objects.create_superuser(phone="+22370007701", password="x-Pass-2026", display_name="Admin")
        self.t0 = timezone.now().replace(microsecond=0)

    def subscription(self, *, plan=Plan.PRO, expires_in=timedelta(days=20)):
        sub, _ = Subscription.objects.update_or_create(
            seller=self.shop,
            defaults={"plan": plan, "expires_at": None if expires_in is None else self.t0 + expires_in},
        )
        Subscription.objects.filter(pk=sub.pk).update(created_at=self.t0 - timedelta(days=5))
        return sub

    def at(self, moment):
        return mock.patch("django.utils.timezone.now", return_value=moment)

    def cycle(self, start, duration):
        with self.at(start):
            suspend_shop(self.shop, actor=self.team, reason="Controle")
        with self.at(start + duration):
            reactivate_shop(self.shop, actor=self.team, reason="Verifiee")

    def expiry(self):
        return Subscription.objects.get(seller=self.shop).expires_at

    def extensions(self):
        return AuditLog.objects.filter(action=EXTENSION_ACTION)

    def test_extended_by_the_suspension_duration(self):
        self.subscription()
        self.cycle(self.t0, timedelta(days=3, hours=2))
        self.assertEqual(self.expiry(), self.t0 + timedelta(days=23, hours=2))
        entry = self.extensions().get()
        suspension = AuditLog.objects.get(action="shop.suspended")
        self.assertEqual((entry.entity_type, entry.entity_id), ("SellerProfile", self.shop.pk))
        self.assertEqual(entry.metadata["suspension_log_id"], suspension.pk)
        self.assertEqual(entry.metadata["seconds"], 3 * 86400 + 7200)

    def test_double_reactivation_adds_nothing(self):
        self.subscription()
        self.cycle(self.t0, timedelta(days=3))
        with self.assertRaises(SuspensionError):
            reactivate_shop(self.shop, actor=self.team, reason="Encore")
        self.assertEqual(self.expiry(), self.t0 + timedelta(days=23))
        self.assertEqual(self.extensions().count(), 1)

    def test_one_suspension_is_counted_once(self):
        self.subscription()
        self.cycle(self.t0, timedelta(days=3))
        replay = AuditLog.objects.filter(action="shop.reactivated").latest("pk")
        self.assertIsNone(extend_after_suspension(self.shop, reactivation_log=replay))
        self.assertEqual(self.expiry(), self.t0 + timedelta(days=23))

    def test_each_suspension_counts_for_itself(self):
        self.subscription()
        self.cycle(self.t0, timedelta(days=3))
        self.cycle(self.t0 + timedelta(days=5), timedelta(days=1))
        self.assertEqual(self.expiry(), self.t0 + timedelta(days=24))
        self.assertEqual(self.extensions().count(), 2)

    def test_without_active_subscription_nothing_happens(self):
        cases = {
            "gratuit": dict(plan=Plan.FREE),
            "sans echeance": dict(expires_in=None),
            "deja echu a la suspension": dict(expires_in=timedelta(days=-1)),
            "echu pendant la suspension (Q4)": dict(expires_in=timedelta(days=1)),
        }
        for offset, (label, case) in enumerate(cases.items()):
            with self.subTest(label):
                self.subscription(**case)
                before = self.expiry()
                self.cycle(self.t0 + timedelta(minutes=offset), timedelta(days=3))
                self.assertEqual(self.expiry(), before)
        self.assertFalse(self.extensions().exists())

    def test_no_subscription_at_all(self):
        Subscription.objects.filter(seller=self.shop).delete()
        self.cycle(self.t0, timedelta(days=3))
        self.assertFalse(Subscription.objects.filter(seller=self.shop).exists())
        self.assertFalse(self.extensions().exists())

    def test_subscription_created_during_the_suspension_is_not_extended(self):
        with self.at(self.t0):
            suspend_shop(self.shop, actor=self.team, reason="Controle")
        Subscription.objects.filter(seller=self.shop).delete()
        sub = self.subscription()
        Subscription.objects.filter(pk=sub.pk).update(created_at=self.t0 + timedelta(hours=1))
        before = self.expiry()
        with self.at(self.t0 + timedelta(days=3)):
            reactivate_shop(self.shop, actor=self.team, reason="Verifiee")
        self.assertEqual(self.expiry(), before)

    def test_reactivation_without_suspension_log(self):
        self.subscription()
        SellerProfile.objects.filter(pk=self.shop.pk).update(is_active=False)
        reactivate_shop(self.shop, actor=self.team, reason="Ancienne suspension")
        self.assertEqual(self.expiry(), self.t0 + timedelta(days=20))
