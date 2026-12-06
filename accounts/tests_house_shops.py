"""SPEC_06 F2 : boutiques maison."""

from __future__ import annotations

import contextlib
import io
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.forms import SellerProfileForm
from accounts.models import SellerProfile
from accounts.services.sms import send_sms as account_send_sms
from core.services.shop_stats import new_signups, shop_breakdown
from core.testing_helpers import honeypot_ok
from distrib.models import ResellerInvite
from distrib.services.invites import invite_reseller, pending_invites_for
from distrib.services.phones import build_e164
from distrib.tests_models import make_distributor, make_seller
from notifications.models import Notification
from notifications.services.dispatcher import send_notification
from notifications.services.sms import send_sms
from orders.testing_confirmation import make_sale
from subscriptions.models import SubscriptionPayment
from subscriptions.services.payment import PaymentNotAllowed, create_orange_payment

User = get_user_model()
HOUSE_PHONE = "+22301000001"
SMS_ON = override_settings(
    SMS_NOTIFICATIONS_ENABLED=True, ORANGE_SMS_API_KEY="cle-test", ORANGE_SMS_BASE_URL="https://sms.invalid"
)


def make_house(phone=HOUSE_PHONE, name="Maison 1"):
    seller = make_seller(phone, name)
    seller.is_house_shop = True
    seller.save()
    return seller


def make_staff():
    return User.objects.create_superuser(phone="+22379999999", password="x", display_name="Equipe")


class AdminOnlyFlagTests(TestCase):
    def test_the_seller_cannot_change_the_flag(self) -> None:
        seller = make_seller("+22370000001")
        self.assertNotIn("is_house_shop", SellerProfileForm.Meta.fields)
        self.client.force_login(seller.user)
        self.client.post(
            reverse("seller_profile"), {"display_name": "Awa", "business_name": "B", "is_house_shop": "on"}
        )
        seller.refresh_from_db()
        self.assertEqual(seller.business_name, "B")
        self.assertFalse(seller.is_house_shop)

    def test_admin_shows_filters_and_edits_the_flag(self) -> None:
        shop_admin = admin.site._registry[SellerProfile]
        self.assertIn("is_house_shop", shop_admin.list_display)
        self.assertIn("is_house_shop", shop_admin.list_filter)
        seller = make_house()
        self.client.force_login(make_staff())
        page = self.client.get(reverse("admin:accounts_sellerprofile_change", args=[seller.pk]))
        self.assertContains(page, 'name="is_house_shop"')


@SMS_ON
class NothingIsSentTests(TestCase):
    def test_no_sms_to_a_house_shop(self) -> None:
        make_house()
        make_house("+22377000001", "Maison 2")  # numero hors plage reservee
        with mock.patch("notifications.services.sms.requests.post") as post:
            for phone in (HOUSE_PHONE, "+22301000999", "+22377000001"):
                self.assertFalse(send_sms(phone, "Bonjour"))
        post.assert_not_called()

    def test_other_numbers_are_still_served(self) -> None:
        make_house()
        with mock.patch("notifications.services.sms.requests.post") as post:
            self.assertTrue(send_sms("+22370000009", "Bonjour"))
        post.assert_called_once()

    def test_no_notification_on_any_channel(self) -> None:
        make_house()
        with mock.patch("notifications.services.sms.requests.post") as post:
            for channel in (Notification.Channel.SMS, Notification.Channel.WHATSAPP):
                notif = send_notification(recipient_phone=HOUSE_PHONE, message="x", channel=channel)
                self.assertEqual(notif.status, Notification.Status.FAILED)
                self.assertIn("Boutique maison", notif.error_message)
        post.assert_not_called()

    def test_account_sms_is_not_sent(self) -> None:
        make_house()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            account_send_sms(HOUSE_PHONE, "code")
        self.assertEqual(out.getvalue(), "")


class NoTeamLinkTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.house = make_house()
        self.sale, _ = make_sale(self.house)
        self.client.force_login(make_staff())

    def test_no_whatsapp_link_towards_a_house_shop(self) -> None:
        for url in (
            reverse("assist:done", args=[self.house.pk, self.sale.pk]),
            reverse("platform_admin_shops"),
            reverse("platform_admin_shop_report", args=[self.house.pk]),
        ):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertNotContains(resp, "wa.me/22301000001")
                self.assertContains(resp, "Boutique maison")

    def test_other_shops_keep_their_link(self) -> None:
        make_seller("+22370000001")
        self.assertContains(self.client.get(reverse("platform_admin_shops")), "wa.me/22370000001")


class SubscriptionAndPasswordTests(TestCase):
    def test_no_orange_money_payment_for_a_house_shop(self) -> None:
        house = make_house()
        with mock.patch("subscriptions.services.orange_money.initiate_payment") as call:
            with self.assertRaises(PaymentNotAllowed):
                create_orange_payment(seller=house, plan="pro", phone="+22370000001", request=mock.Mock())
        call.assert_not_called()
        self.assertEqual(SubscriptionPayment.objects.count(), 0)

    def test_password_is_managed_by_the_team(self) -> None:
        house = make_house()
        self.client.force_login(house.user)
        page = self.client.get(reverse("seller_settings"))
        self.assertContains(page, "géré par l'équipe HayaFlash")
        self.assertNotContains(page, 'value="change_password"')
        self.client.post(
            reverse("seller_settings"),
            {
                "action": "change_password",
                "current_password": "x",
                "new_password": "Nouveau-Mot-2026",
                "confirm_password": "Nouveau-Mot-2026",
            },
        )
        house.user.refresh_from_db()
        self.assertTrue(house.user.check_password("x"))


class DistribRegistrationTests(TestCase):
    def test_a_fictitious_number_can_be_invited_then_registered(self) -> None:
        cache.clear()
        phone, error = build_e164("223", "01 00 00 07")
        self.assertEqual((phone, error), ("+22301000007", ""))
        invite = invite_reseller(distributor=make_distributor(), display_name="Maison 7", phone=phone)
        client = Client()
        resp = client.post(
            reverse("register"),
            {
                "phone": "+223 01 00 00 07",
                "password": "Boutique-Maison-2026",
                "password2": "Boutique-Maison-2026",
                "business_name": "Maison Sept",
                "accept_terms": "1",
                **honeypot_ok(),
            },
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(phone=phone)
        self.assertEqual([i.pk for i in pending_invites_for(user)], [invite.pk])


class StatisticsTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.house = make_house()
        self.direct = make_seller("+22370000001", "Directe")
        self.affiliated = make_seller("+22370000002", "Affiliee")
        self.invited = make_seller("+22370000003", "Invitee")
        self.verified = make_seller("+22370000004", "Verifiee")
        self.verified.trust_level = 1
        self.verified.save()
        distributor = make_distributor()
        ResellerInvite.objects.create(
            distributor=distributor, display_name="A", phone="+22370000002",
            status=ResellerInvite.Status.ACCEPTED, seller=self.affiliated,
        )
        ResellerInvite.objects.create(distributor=distributor, display_name="I", phone="+22370000003")

    def test_shops_are_counted_separately(self) -> None:
        self.assertEqual(shop_breakdown(), {"direct": 3, "affiliated": 1, "house": 1, "distributors": 1})

    def test_new_signups_to_take_care_of(self) -> None:
        self.assertEqual([s.pk for s in new_signups()], [self.direct.pk])

    def test_platform_dashboard_shows_both(self) -> None:
        self.client.force_login(make_staff())
        resp = self.client.get(reverse("platform_admin"))
        self.assertContains(resp, "Nouvelles inscriptions à prendre en charge")
        self.assertContains(resp, "Boutique Directe")
        self.assertNotContains(resp, "Boutique Maison 1")
        self.assertContains(resp, "Boutiques maison")
        self.assertContains(resp, "Vendeuses directes")
