"""Boutique suspendue : aucune ouverture de vente deja programmee (manuelle, Celery, admin)."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile, User
from core.models import AuditLog
from flash_sales.admin import FlashSaleAdminForm
from flash_sales.models import FlashSale, FlashSaleStatus, SaleOpeningRefused
from flash_sales.services.rules import SHOP_SUSPENDED_OPENING_MESSAGE
from flash_sales.tasks import auto_open_scheduled_sales


class SuspendedShopCannotOpenTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.user = User.objects.create_user(phone="+22370000911", password="x", display_name="Vendeuse")
        self.shop = SellerProfile.objects.create(user=self.user, business_name="Boutique S")
        start = timezone.now() - timedelta(minutes=5)
        self.sale = FlashSale.objects.create(
            owner=self.shop, title="Programmee", start_time=start,
            end_time=start + timedelta(hours=1), status=FlashSaleStatus.SCHEDULED,
        )
        self._set_active(False)

    def _set_active(self, active: bool) -> None:
        SellerProfile.objects.filter(pk=self.shop.pk).update(is_active=active)
        self.sale = FlashSale.objects.get(pk=self.sale.pk)

    def _assert_still_scheduled(self) -> None:
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, FlashSaleStatus.SCHEDULED)

    def test_open_sale_is_refused(self) -> None:
        with self.assertRaisesMessage(SaleOpeningRefused, SHOP_SUSPENDED_OPENING_MESSAGE):
            self.sale.open_sale()
        self._assert_still_scheduled()

    def test_seller_open_view_is_refused(self) -> None:
        # Seconde barriere : sans le middleware de lecture seule (qui repond 403
        # avant la vue, voir accounts/tests_suspension_readonly.py), la vue refuse aussi.
        without_guard = self.modify_settings(
            MIDDLEWARE={"remove": "accounts.middleware.SuspendedShopReadOnlyMiddleware"}
        )
        without_guard.enable()
        self.addCleanup(without_guard.disable)
        self.client.force_login(self.user)
        response = self.client.post(reverse("flash_sales:open", args=[self.sale.pk]), follow=True)
        self.assertIn(SHOP_SUSPENDED_OPENING_MESSAGE, [str(m) for m in response.context["messages"]])
        self._assert_still_scheduled()

    def test_auto_open_skips_and_traces_once(self) -> None:
        auto_open_scheduled_sales()
        auto_open_scheduled_sales()
        self._assert_still_scheduled()
        log = AuditLog.objects.get(action="flashsale.open_refused")
        self.assertEqual(log.metadata["reason"], SHOP_SUSPENDED_OPENING_MESSAGE)

    def test_admin_cannot_force_live(self) -> None:
        data = {
            "title": self.sale.title, "owner": self.shop.pk, "status": FlashSaleStatus.LIVE,
            "start_time": self.sale.start_time, "end_time": self.sale.end_time,
        }
        form = FlashSaleAdminForm(data=data, instance=self.sale)
        form.is_valid()
        self.assertIn(SHOP_SUSPENDED_OPENING_MESSAGE, form.non_field_errors())

    def test_reactivated_shop_can_open(self) -> None:
        self._set_active(True)
        auto_open_scheduled_sales()
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.status, FlashSaleStatus.LIVE)
