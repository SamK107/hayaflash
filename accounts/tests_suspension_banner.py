"""Boutique suspendue : bandeau, accueil vendeur et texte de l'action admin."""

from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import SellerProfile, User
from accounts.services.suspension import suspend_shop

BANNER = "Boutique suspendue."
CONTACT = "contact@hayaflash.com"


class SuspensionBannerTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.user = User.objects.create_user(phone="+22370000921", password="x", display_name="Vendeuse")
        self.shop = SellerProfile.objects.create(user=self.user, business_name="Boutique B")
        self.client.force_login(self.user)

    def _suspend(self) -> None:
        suspend_shop(self.shop, actor=None, reason="Test bandeau")

    def _pages(self):
        return [
            reverse(name)
            for name in (
                "seller_home", "orders:seller_dashboard", "orders:seller_deliveries_dashboard",
                "flash_sales:list", "seller_profile", "subscriptions:subscription",
            )
        ]

    def test_banner_on_seller_pages(self) -> None:
        self._suspend()
        for url in self._pages():
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertContains(resp, BANNER)
                self.assertContains(resp, CONTACT)
                self.assertContains(resp, "Vous pouvez consulter vos commandes et vos livraisons.")

    def test_no_banner_for_active_shop(self) -> None:
        for url in self._pages():
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), BANNER)

    def test_no_banner_on_buyer_pages_or_fragments(self) -> None:
        self._suspend()
        self.assertNotContains(self.client.get("/ventes/"), BANNER)
        fragment = self.client.get(reverse("orders:seller_dashboard_orders"), HTTP_HX_REQUEST="true")
        self.assertNotContains(fragment, BANNER)

    def test_home_hides_create_buttons(self) -> None:
        self.assertContains(self.client.get(reverse("seller_home")), "Créer ma première vente")
        self._suspend()
        resp = self.client.get(reverse("seller_home"))
        self.assertNotContains(resp, "Créer une vente flash")
        self.assertNotContains(resp, "Créer ma première vente")
        self.assertNotContains(resp, "Lancez votre première vente flash")


class SuspensionAdminTextTests(TestCase):
    def test_confirmation_page_describes_reality(self) -> None:
        cache.clear()
        staff = User.objects.create_superuser(phone="+22370000922", password="x", display_name="Equipe")
        user = User.objects.create_user(phone="+22370000923", password="x", display_name="V")
        shop = SellerProfile.objects.create(user=user, business_name="Boutique T")
        self.client.force_login(staff)
        resp = self.client.post(
            reverse("admin:accounts_sellerprofile_changelist"),
            {"action": "suspend_shops", "index": 0, "select_across": 0, "_selected_action": [shop.pk]},
        )
        text = " ".join(resp.content.decode().split())
        for expected in (
            "en lecture seule ses commandes et ses livraisons",
            "export CSV, notes vocales",
            "Toute modification est refusée",
            "Seul le changement de mot de passe reste possible",
            "restent en attente pendant la suspension",
            "le délai de 48 h repart de zéro",
            "Les accès grossiste (Distrib) ne sont pas bloqués",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotIn("les ventes et commandes existantes restent consultables", text)
