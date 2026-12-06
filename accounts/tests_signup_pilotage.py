"""Prise en charge (admin), tuile « Nouvelles inscriptions » et colonne Origine."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile
from accounts.services.signup import signup_summary
from core.models import AuditLog

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        self._n = 0
        self.staff = User.objects.create_superuser(phone="+22379000011", password="x", display_name="Equipe")
        self.client.force_login(self.staff)

    def shop(self, origin, *, days_ago=0, handled=False, name=None):
        self._n += 1
        user = User.objects.create_user(phone=f"+223701100{self._n:02d}", password="x", display_name="V")
        seller = SellerProfile.objects.create(user=user, business_name=name or f"Shop {self._n}", signup_origin=origin)
        SellerProfile.objects.filter(pk=seller.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago),
            handled_at=timezone.now() if handled else None,
        )
        seller.refresh_from_db()
        return seller

    def population(self):
        self.shop("direct")
        self.shop("direct", days_ago=6, handled=True)
        self.shop("partner_link", days_ago=1)
        self.shop("partner_code", days_ago=30)  # ancienne mais jamais traitee
        self.shop("reseller_invite", days_ago=8, handled=True)
        self.shop("team")
        self.shop("unknown")


class SummaryTests(Base):
    def test_seven_day_figures_and_backlog(self):
        self.population()
        summary = signup_summary()
        self.assertEqual(summary["total"], 3)
        self.assertEqual(
            [(row["key"], row["count"]) for row in summary["by_origin"]],
            [("direct", 2), ("partner_link", 1), ("partner_code", 0), ("reseller_invite", 0)],
        )
        self.assertEqual(summary["to_handle"], 3)

    def test_tile_is_displayed_with_a_link_to_the_backlog(self):
        self.population()
        page = self.client.get(reverse("platform_admin"))
        self.assertEqual(page.context["signups"]["to_handle"], 3)
        self.assertContains(page, "Nouvelles inscriptions (7 jours)")
        self.assertContains(page, "Inscription directe : <strong>2</strong>", html=False)
        self.assertContains(page, reverse("admin:accounts_sellerprofile_changelist") + "?a_traiter=1")


class MarkHandledTests(Base):
    url = "admin:accounts_sellerprofile_changelist"

    def run_action(self, *shops):
        return self.client.post(
            reverse(self.url),
            {"action": "mark_shops_handled", "_selected_action": [s.pk for s in shops]},
            follow=True,
        )

    def test_sets_date_audits_and_lowers_the_counter(self):
        shop = self.shop("direct")
        self.shop("partner_link")
        self.assertEqual(signup_summary()["to_handle"], 2)
        self.run_action(shop)
        shop.refresh_from_db()
        self.assertIsNotNone(shop.handled_at)
        log = AuditLog.objects.get(action="seller.handled")
        self.assertEqual((log.entity_type, log.entity_id, log.actor), ("SellerProfile", shop.pk, self.staff))
        self.assertEqual(log.metadata, {"seller_code": shop.seller_code, "origin": "direct"})
        self.assertEqual(signup_summary()["to_handle"], 1)

    def test_replay_changes_nothing(self):
        shop = self.shop("direct")
        self.run_action(shop)
        shop.refresh_from_db()
        first = shop.handled_at
        self.run_action(shop)
        shop.refresh_from_db()
        self.assertEqual(shop.handled_at, first)
        self.assertEqual(AuditLog.objects.filter(action="seller.handled").count(), 1)

    def test_view_only_staff_cannot_mark(self):
        shop = self.shop("direct")
        viewer = User.objects.create_user(phone="+22379000012", password="x", display_name="Lecture", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename="view_sellerprofile"))
        self.client.force_login(viewer)
        self.run_action(shop)
        shop.refresh_from_db()
        self.assertIsNone(shop.handled_at)
        self.assertFalse(AuditLog.objects.filter(action="seller.handled").exists())

    def test_backlog_filter(self):
        self.population()
        changelist = self.client.get(reverse(self.url) + "?a_traiter=1").context["cl"]
        self.assertEqual(
            sorted(s.signup_origin for s in changelist.result_list), ["direct", "partner_code", "partner_link"]
        )


class ShopListOriginTests(Base):
    def get(self, query=""):
        return self.client.get(reverse("platform_admin_shops") + query)

    def names(self, response):
        return [row["name"] for row in response.context["shops"]]

    def test_column_shows_the_origin(self):
        self.shop("partner_code")
        page = self.get()
        self.assertContains(page, ">Origine</th>")
        self.assertContains(page, '<td class="px-3 py-2">Code partenaire</td>')

    def test_filter_keeps_global_rank_recent_order_and_search(self):
        self.shop("direct", days_ago=3, name="Alpha")
        self.shop("team", days_ago=2, name="Bravo")
        self.shop("direct", days_ago=1, name="Charlie")
        page = self.get("?origine=direct&ordre=recent")
        self.assertEqual(self.names(page), ["Charlie", "Alpha"])
        self.assertEqual([r["rank"] for r in page.context["shops"]], [3, 1])
        self.assertEqual(self.names(self.get("?origine=direct&q=char")), ["Charlie"])
        self.assertContains(page, '<option value="direct" selected>')
        self.assertContains(page, '<input type="hidden" name="ordre" value="recent">')
        self.assertContains(page, 'href="?origine=direct"')  # bascule vers « plus anciennes »

    def test_sort_toggle_keeps_the_filter(self):
        self.assertContains(self.get("?origine=team"), 'href="?ordre=recent&amp;origine=team"')

    def test_unknown_filter_value_is_ignored(self):
        self.shop("direct")
        page = self.get('?origine="><script>')
        self.assertEqual(len(page.context["shops"]), 1)
        self.assertEqual(page.context["origin"], "")

    def test_staff_only(self):
        self.client.logout()
        self.assertEqual(self.get("?origine=direct").status_code, 302)
        plain = User.objects.create_user(phone="+22379000013", password="x", display_name="V")
        self.client.force_login(plain)
        self.assertEqual(self.get("?origine=direct").status_code, 302)
