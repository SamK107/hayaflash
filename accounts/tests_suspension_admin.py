"""« Is active » d'une boutique : lecture seule dans l'admin (le journal d'audit ne se contourne plus)."""

from __future__ import annotations

from django.contrib import admin
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.admin import SellerProfileInline
from accounts.models import SellerProfile, User
from core.models import AuditLog

HELP_FRAGMENT = "Réactiver la boutique"


def _post_data(response, **extra) -> dict:
    """Rejoue le formulaire admin tel qu'affiche (formulaire principal et blocs)."""
    forms = [response.context["adminform"].form]
    for inline in response.context["inline_admin_formsets"]:
        forms.append(inline.formset.management_form)
        forms.extend(inline.formset.forms)
    data = {}
    for form in forms:
        for bound in form:
            value = bound.value()
            if value is None or value is False or bound.field.widget.needs_multipart_form:
                continue
            if bound.field.widget.__class__.__name__ == "AdminSplitDateTime":
                continue
            data[bound.html_name] = value
    data.update(extra)
    return data


class ShopActiveReadOnlyAdminTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.staff = User.objects.create_superuser(phone="+22370000931", password="x", display_name="Equipe")
        self.user = User.objects.create_user(phone="+22370000932", password="x", display_name="Vendeuse")
        self.shop = SellerProfile.objects.create(user=self.user, business_name="Boutique R")
        self.client.force_login(self.staff)

    def test_shop_form_shows_read_only_field_with_hint(self) -> None:
        response = self.client.get(reverse("admin:accounts_sellerprofile_change", args=[self.shop.pk]))
        self.assertNotIn("is_active", response.context["adminform"].form.fields)
        self.assertContains(response, HELP_FRAGMENT)

    def test_posting_unchecked_box_on_shop_form_changes_nothing(self) -> None:
        url = reverse("admin:accounts_sellerprofile_change", args=[self.shop.pk])
        data = _post_data(self.client.get(url), business_name="Boutique R2")
        data.pop("is_active", None)  # case decochee
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.business_name, "Boutique R2")
        self.assertTrue(self.shop.is_active)
        self.assertFalse(AuditLog.objects.filter(action__startswith="shop.").exists())

    def test_user_form_inline_shows_read_only_field_with_hint(self) -> None:
        response = self.client.get(reverse("admin:accounts_user_change", args=[self.user.pk]))
        formset = response.context["inline_admin_formsets"][0].formset
        self.assertNotIn("is_active", formset.forms[0].fields)
        self.assertContains(response, HELP_FRAGMENT)

    def test_user_inline_formset_ignores_submitted_shop_flag(self) -> None:
        request = RequestFactory().post("/")
        request.user = self.staff
        formset_class = SellerProfileInline(User, admin.site).get_formset(request, self.user)
        self.assertNotIn("is_active", formset_class.form.base_fields)

    def test_suspend_action_still_works(self) -> None:
        response = self.client.post(
            reverse("admin:accounts_sellerprofile_changelist"),
            {"action": "suspend_shops", "_selected_action": [self.shop.pk], "apply": "1", "reason": "Plainte"},
        )
        self.assertEqual(response.status_code, 302)
        self.shop.refresh_from_db()
        self.assertFalse(self.shop.is_active)
        self.assertEqual(AuditLog.objects.get(action="shop.suspended").entity_id, self.shop.pk)
