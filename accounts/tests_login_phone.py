"""SPEC_06 F3.4 : changement du numero de connexion, par l'admin seulement."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.services.login_phone import change_login_phone
from core.models import AuditLog
from distrib.models import ResellerInvite
from distrib.tests_models import make_distributor, make_seller
from orders.models import Order, UnhonoredOrder
from orders.services.unhonored import record_unhonored_order
from orders.testing_confirmation import make_sale, place_order
from subscriptions.models import Plan, Subscription

User = get_user_model()
OLD, NEW = "+22370000001", "+22375000001"
ACTION = "account.login_phone_changed"


class LoginPhoneTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller(OLD)
        self.staff = User.objects.create_superuser(phone="+22379999999", password="x", display_name="Equipe")

    def change(self, phone=NEW, actor=None, reason="Demande vérifiée par appel"):
        return change_login_phone(self.seller.user, phone, actor=actor or self.staff, reason=reason)

    def test_history_is_kept_and_the_change_is_audited(self) -> None:
        sale, product = make_sale(self.seller)
        order = place_order(sale, product)
        record_unhonored_order(order)
        sub, _ = Subscription.objects.get_or_create(seller=self.seller, defaults={"plan": Plan.FREE})
        invite = ResellerInvite.objects.create(
            distributor=make_distributor(), display_name="A", phone=OLD,
            status=ResellerInvite.Status.ACCEPTED, seller=self.seller,
        )
        self.assertEqual(self.change(), [])
        self.seller.user.refresh_from_db()
        self.assertEqual(self.seller.user.phone, NEW)
        self.assertFalse(self.seller.user.is_phone_verified)
        self.assertEqual(Order.service_objects.get(flash_sale__owner__user__phone=NEW).pk, order.pk)
        self.assertEqual(Subscription.objects.get(seller__user__phone=NEW).pk, sub.pk)
        self.assertEqual(ResellerInvite.objects.get(seller__user__phone=NEW).pk, invite.pk)
        self.assertEqual(UnhonoredOrder.objects.get().seller_id, self.seller.pk)
        entry = AuditLog.objects.get(action=ACTION)
        self.assertEqual((entry.actor, entry.entity_id), (self.staff, self.seller.user.pk))
        self.assertNotIn("75000001", str(entry.metadata))
        self.assertNotIn("70000001", str(entry.metadata))
        resp = self.client.post(reverse("login"), {"phone": NEW, "password": "x"})
        self.assertEqual(resp.status_code, 302)

    def test_pending_invitations_on_the_old_number_are_reported(self) -> None:
        ResellerInvite.objects.create(distributor=make_distributor(), display_name="A", phone=OLD)
        warnings = self.change()
        self.assertEqual(len(warnings), 1)
        self.assertIn("Gros Bamako", warnings[0])

    def test_only_staff_may_change_it(self) -> None:
        with self.assertRaises(PermissionDenied):
            self.change(actor=self.seller.user)

    def test_only_a_superuser_may_change_a_team_account(self) -> None:
        member = User.objects.create_user(phone="+22378888888", password="x", display_name="M", is_staff=True)
        with self.assertRaises(PermissionDenied):
            change_login_phone(self.staff, NEW, actor=member, reason="Test")

    def test_refusals_change_nothing(self) -> None:
        make_seller("+22372222222", "Autre")
        for kwargs in (
            {"phone": "+22372222222"},
            {"phone": "75000001"},
            {"phone": "abc"},
            {"phone": OLD},
            {"reason": "  "},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                self.change(**kwargs)
        self.seller.user.refresh_from_db()
        self.assertEqual(self.seller.user.phone, OLD)
        self.assertFalse(AuditLog.objects.filter(action=ACTION).exists())

    def test_admin_action(self) -> None:
        self.client.force_login(self.staff)
        url = reverse("admin:accounts_user_changelist")
        data = {"action": "change_phone", "_selected_action": [str(self.seller.user.pk)]}
        form = self.client.post(url, data)
        self.assertContains(form, 'name="new_phone"')
        resp = self.client.post(url, {**data, "apply": "1", "new_phone": NEW, "reason": "Vérifiée"})
        self.assertEqual(resp.status_code, 302)
        self.seller.user.refresh_from_db()
        self.assertEqual(self.seller.user.phone, NEW)
