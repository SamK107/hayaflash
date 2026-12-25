"""Origine de la boutique sur chaque chemin de création, et audit à l'inscription."""

from __future__ import annotations

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import SellerProfile, SignupOrigin
from accounts.services.auth import register_user
from core.models import AuditLog
from core.testing_helpers import honeypot_ok
from distrib.models import Distributor, ResellerInvite
from partners.models import Referral
from partners.services.attribution import COOKIE_NAME
from partners.tests_models import make_partner

User = get_user_model()
PHONE = "+22370000061"
PASSWORD = "motdepasse-solide-8"
SHOP = "Boutique Awa"


def payload(**extra):
    data = {
        "business_name": SHOP,
        "phone": PHONE,
        "password": PASSWORD,
        "password2": PASSWORD,
        "accept_terms": "1",
        **honeypot_ok(),
    }
    data.update(extra)
    return data


def invite(phone=PHONE, *, active=True, status=ResellerInvite.Status.INVITED):
    owner = User.objects.create_user(phone="+22376000001", password="x", display_name="Grossiste")
    distributor = Distributor.objects.create(user=owner, business_name="Grossiste Test", is_active=active)
    return ResellerInvite.objects.create(distributor=distributor, display_name="Awa", phone=phone, status=status)


class Base(TestCase):
    def setUp(self):
        cache.clear()

    def register(self, **extra):
        response = self.client.post(reverse("register"), payload(**extra))
        self.assertEqual(response.status_code, 302)
        return SellerProfile.objects.get(user__phone=PHONE)


class RegistrationOriginTests(Base):
    def test_direct(self):
        self.assertEqual(self.register().signup_origin, SignupOrigin.DIRECT)

    def test_partner_code(self):
        make_partner(code="AWA2026")
        self.assertEqual(self.register(partner_code="AWA2026").signup_origin, SignupOrigin.PARTNER_CODE)

    def test_partner_link(self):
        make_partner(code="AWA2026")
        self.client.cookies[COOKIE_NAME] = "AWA2026"
        self.assertEqual(self.register().signup_origin, SignupOrigin.PARTNER_LINK)

    def test_unknown_partner_code_is_direct(self):
        self.assertEqual(self.register(partner_code="NOPE2026").signup_origin, SignupOrigin.DIRECT)

    @override_settings(DISTRIB_ENABLED=True)
    def test_pending_reseller_invite(self):
        invite()
        self.assertEqual(self.register().signup_origin, SignupOrigin.RESELLER_INVITE)

    @override_settings(DISTRIB_ENABLED=True)
    def test_answered_or_inactive_invite_is_direct(self):
        invite(status=ResellerInvite.Status.REVOKED)
        self.assertEqual(self.register().signup_origin, SignupOrigin.DIRECT)

    @override_settings(DISTRIB_ENABLED=True)
    def test_inactive_distributor_is_direct(self):
        invite(active=False)
        self.assertEqual(self.register().signup_origin, SignupOrigin.DIRECT)

    @override_settings(DISTRIB_ENABLED=False)
    def test_invite_ignored_when_distrib_is_off(self):
        invite()
        self.assertEqual(self.register().signup_origin, SignupOrigin.DIRECT)

    @override_settings(DISTRIB_ENABLED=True)
    def test_partner_wins_over_invite(self):
        make_partner(code="AWA2026")
        invite()
        self.assertEqual(self.register(partner_code="AWA2026").signup_origin, SignupOrigin.PARTNER_CODE)

    @override_settings(DISTRIB_ENABLED=True)
    def test_failing_invite_lookup_falls_back_to_direct(self):
        with patch("accounts.services.signup._has_pending_invite", side_effect=RuntimeError("boom")):
            self.assertEqual(self.register().signup_origin, SignupOrigin.DIRECT)


class RegistrationAuditTests(Base):
    def test_exactly_one_line_without_phone_or_password(self):
        seller = self.register()
        log = AuditLog.objects.get(action="seller.registered")
        self.assertEqual((log.entity_type, log.entity_id, log.actor), ("SellerProfile", seller.pk, seller.user))
        self.assertEqual(
            log.metadata, {"seller_code": seller.seller_code, "business_name": SHOP, "origin": "direct"}
        )
        dumped = json.dumps(log.metadata)
        self.assertNotIn("70000061", dumped)
        self.assertNotIn(PASSWORD, dumped)

    def test_partner_id_is_recorded(self):
        partner = make_partner(code="AWA2026")
        self.register(partner_code="AWA2026")
        log = AuditLog.objects.get(action="seller.registered")
        self.assertEqual((log.metadata["origin"], log.metadata["partner_id"]), ("partner_code", partner.pk))
        self.assertEqual(Referral.objects.count(), 1)

    def test_refused_registration_writes_nothing(self):
        self.client.post(reverse("register"), payload(accept_terms=""))
        self.assertFalse(AuditLog.objects.filter(action="seller.registered").exists())

    def test_audit_failure_never_breaks_registration(self):
        with patch("accounts.services.signup.audit", side_effect=RuntimeError("boom +22370000061")):
            with self.assertLogs("accounts.services.signup", level="ERROR") as logs:
                self.register()
        self.assertNotIn("70000061", "\n".join(logs.output))

    def test_database_error_in_audit_keeps_the_account(self):
        """Sous PostgreSQL, seul le point de sauvegarde garde la transaction utilisable."""

        def broken(*args, **kwargs):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM table_inexistante")

        with patch("accounts.services.signup.audit", side_effect=broken):
            with self.assertLogs("accounts.services.signup", level="ERROR"):
                seller = self.register()
        self.assertEqual(seller.signup_origin, SignupOrigin.DIRECT)


class OtherCreationPathTests(TestCase):
    def test_register_user_service_is_direct(self):
        user = register_user(
            {"phone": PHONE, "password": PASSWORD, "display_name": SHOP, "business_name": SHOP,
             "create_seller_profile": True}
        )
        self.assertEqual(user.seller_profile.signup_origin, SignupOrigin.DIRECT)

    def staff(self):
        admin_user = User.objects.create_superuser(phone="+22379000009", password="x", display_name="Admin")
        self.client.force_login(admin_user)
        return admin_user

    def test_admin_shop_add_is_team(self):
        self.staff()
        owner = User.objects.create_user(phone=PHONE, password="x", display_name="V")
        response = self.client.post(
            reverse("admin:accounts_sellerprofile_add"),
            {"user": owner.pk, "business_name": SHOP, "trust_level": "0", "public_slug": "boutique-equipe"},
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        self.assertEqual(SellerProfile.objects.get(user=owner).signup_origin, SignupOrigin.TEAM)

    def test_admin_user_inline_is_team(self):
        self.staff()
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "phone": PHONE,
                "display_name": "V",
                "password1": PASSWORD,
                "password2": PASSWORD,
                "usable_password": "true",
                "seller_profile-TOTAL_FORMS": "1",
                "seller_profile-INITIAL_FORMS": "0",
                "seller_profile-MIN_NUM_FORMS": "0",
                "seller_profile-MAX_NUM_FORMS": "1",
                "seller_profile-0-business_name": SHOP,
                "seller_profile-0-trust_level": "0",
                "seller_profile-0-public_slug": "boutique-inline",
            },
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:3000])
        self.assertEqual(SellerProfile.objects.get(user__phone=PHONE).signup_origin, SignupOrigin.TEAM)
