"""SPEC_06 F3.3 : numero qui recoit les paiements, cote vendeuse et admin."""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import SellerProfile
from accounts.services.payment_number import mask_phone
from accounts.services.suspension import suspend_shop
from core.models import AuditLog
from core.testing_helpers import honeypot_ok
from distrib.tests_models import make_seller

User = get_user_model()
NOTICE = (
    "Ce numéro est affiché à tes clientes pour qu'elles te paient directement. HayaFlash ne "
    "prélève rien sur ce numéro et ne te demandera jamais ton code secret Orange Money."
)
BUTTON = "Numéro qui reçoit les paiements de mes clientes"
CHECKBOX = "Mes clientes paient sur un autre numéro Orange Money"
ON = override_settings(CLIENT_CONFIRMATION_ENABLED=True)
ACTION = "shop.payment_phone_changed"


@ON
class SellerPageTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.client.force_login(self.seller.user)
        self.url = reverse("seller_payment_phone")

    def post(self, national="71 11 22 33", password="x", code="223"):
        return self.client.post(
            self.url, {"calling_code": code, "national": national, "current_password": password}
        )

    def saved(self) -> str:
        self.seller.refresh_from_db()
        return self.seller.payment_phone

    def test_page_shows_the_mandatory_text(self) -> None:
        self.assertContains(self.client.get(self.url), NOTICE)

    def test_links_from_the_shop_pages(self) -> None:
        for name in ("seller_settings", "seller_profile"):
            self.assertContains(self.client.get(reverse(name)), BUTTON)

    def test_change_with_the_password_is_saved_and_audited(self) -> None:
        self.assertRedirects(self.post(), self.url)
        self.assertEqual(self.saved(), "+22371112233")
        self.assertIsNotNone(self.seller.payment_phone_changed_at)
        entry = AuditLog.objects.get(action=ACTION)
        self.assertEqual((entry.entity_id, entry.actor), (self.seller.pk, self.seller.user))
        self.assertEqual(entry.metadata["new"], mask_phone("+22371112233"))
        self.assertNotIn("71112233", str(entry.metadata))

    def test_refused_without_the_right_password(self) -> None:
        for password in ("", "mauvais"):
            self.assertEqual(self.post(password=password).status_code, 200)
        self.assertEqual(self.saved(), "")
        self.assertFalse(AuditLog.objects.filter(action=ACTION).exists())

    def test_invalid_number_is_refused(self) -> None:
        self.assertContains(self.post(national="123"), "8 chiffres")
        self.assertEqual(self.saved(), "")

    def test_the_number_can_be_removed(self) -> None:
        self.post()
        self.post(national="")
        self.assertEqual(self.saved(), "")
        self.assertEqual(AuditLog.objects.filter(action=ACTION).count(), 2)

    @override_settings(RATELIMIT_ENABLE=True, RATELIMIT_PAYMENT_PHONE=(2, 60))
    def test_password_attempts_are_limited(self) -> None:
        codes = [self.post(password="mauvais").status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_a_suspended_shop_cannot_change_it(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test")
        self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.saved(), "")

    def test_csrf_is_required(self) -> None:
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.seller.user)
        self.assertEqual(strict.post(self.url, {"national": "71112233"}).status_code, 403)
        self.assertContains(strict.get(self.url), 'name="csrfmiddlewaretoken"')


@ON
class RegistrationTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def register(self, **extra):
        return self.client.post(
            reverse("register"),
            {
                "phone": "+223 70 00 00 09",
                "password": "Boutique-Test-2026",
                "password2": "Boutique-Test-2026",
                "business_name": "Chez Awa",
                "accept_terms": "1",
                **honeypot_ok(),
                **extra,
            },
        )

    def test_optional_checkbox_and_notice(self) -> None:
        resp = self.client.get(reverse("register"))
        self.assertContains(resp, CHECKBOX)
        self.assertContains(resp, NOTICE)

    def test_without_the_checkbox_nothing_is_stored(self) -> None:
        self.assertEqual(self.register(payment_calling_code="223", payment_national="71112233").status_code, 302)
        self.assertEqual(SellerProfile.objects.get().payment_phone, "")

    def test_with_the_checkbox_the_number_is_stored(self) -> None:
        resp = self.register(other_payment_phone="1", payment_calling_code="223", payment_national="71 11 22 33")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(SellerProfile.objects.get().payment_phone, "+22371112233")
        self.assertEqual(AuditLog.objects.filter(action=ACTION).count(), 1)

    def test_an_invalid_number_creates_no_account(self) -> None:
        resp = self.register(other_payment_phone="1", payment_calling_code="223", payment_national="12")
        self.assertContains(resp, "8 chiffres")
        self.assertFalse(User.objects.exists())


class FlagOffTests(TestCase):
    def test_no_interface_when_the_flag_is_off(self) -> None:
        cache.clear()
        self.assertNotContains(self.client.get(reverse("register")), CHECKBOX)
        seller = make_seller("+22370000001")
        self.client.force_login(seller.user)
        self.assertEqual(self.client.get(reverse("seller_payment_phone")).status_code, 404)
        for name in ("seller_settings", "seller_profile"):
            self.assertNotContains(self.client.get(reverse(name)), BUTTON)


class AdminTests(TestCase):
    def test_admin_change_is_dated_and_audited(self) -> None:
        seller = make_seller("+22370000001")
        staff = User.objects.create_superuser(phone="+22379999999", password="x", display_name="Equipe")
        shop_admin = admin.site._registry[SellerProfile]
        seller.payment_phone = "+22371112233"
        form = type("F", (), {"changed_data": ["payment_phone"]})()
        request = type("R", (), {"user": staff, "META": {}})()
        shop_admin.save_model(request, seller, form, True)
        seller.refresh_from_db()
        self.assertIsNotNone(seller.payment_phone_changed_at)
        self.assertEqual(AuditLog.objects.get(action=ACTION).actor, staff)
        self.assertIn("modifié le", shop_admin.payment_phone_info(seller))

    def test_mask(self) -> None:
        self.assertEqual(mask_phone("+22371112233"), "+223******33")
        self.assertEqual(mask_phone(""), "")


@ON
class PaymentPageRenderingTests(TestCase):
    """Recette du 08/12 : champs sans cadre, et phrase annonçant le numéro de connexion aux clientes."""

    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.client.force_login(self.seller.user)

    def test_fields_have_their_frame_styles(self) -> None:
        for name in ("seller_payment_phone", "seller_settings"):
            with self.subTest(page=name):
                self.assertContains(self.client.get(reverse(name)), ".hf-input {")

    def test_login_number_is_never_announced_as_shown_to_clients(self) -> None:
        resp = self.client.get(reverse("seller_payment_phone"))
        self.assertNotContains(resp, "tes clientes voient ton numéro de connexion")
        self.assertContains(resp, "aucun numéro n'est affiché à tes clientes")

    def test_password_field_cannot_be_mistaken_for_the_orange_money_code(self) -> None:
        resp = self.client.get(reverse("seller_payment_phone"))
        label = "Mot de passe de ton compte HayaFlash (celui de la connexion)"
        self.assertContains(resp, label)
        self.assertEqual(resp.context["form"].fields["current_password"].label, label)
        self.assertContains(resp, "Ce n'est <strong>pas</strong> ton code secret Orange Money. Ne le saisis jamais ici.")


@ON
class BrowserAutofillTests(TestCase):
    """F-239 : le navigateur ne doit pas remplir le numero avec un identifiant enregistre."""

    def test_password_field_does_not_invite_login_autofill(self) -> None:
        cache.clear()
        seller = make_seller("+22370000009")
        self.client.force_login(seller.user)
        html = self.client.get(reverse("seller_payment_phone")).content.decode()
        self.assertNotIn('autocomplete="current-password"', html)
        self.assertIn('autocomplete="new-password"', html)
