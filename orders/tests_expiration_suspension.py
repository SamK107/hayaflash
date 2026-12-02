"""Boutique suspendue : l'annulation automatique des commandes en attente (48 h) est suspendue."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.utils import timezone

from accounts.services.suspension import reactivate_shop, suspend_shop
from core.models import AuditLog
from delivery.tests import DeliveryTestFixture
from orders.models import Order, OrderStatus
from orders.services import expiration
from orders.services.expiration import expire_pending_orders


class SuspendedShopExpiryTests(DeliveryTestFixture):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()
        resp = self.api.post("/api/v1/orders/", self._order_body(client_request_id=str(uuid4())), format="json")
        self.assertEqual(resp.status_code, 201, resp.content)
        self.order = Order.service_objects.get(pk=resp.data["id"])
        self._age(self.order, hours=49)
        self.product.refresh_from_db()
        self.reserved_stock = self.product.stock_available

    def _age(self, order: Order, *, hours: int) -> None:
        Order.service_objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(hours=hours))

    def _assert_pending(self) -> None:
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.PENDING)
        self.assertEqual(self.product.stock_available, self.reserved_stock)

    def test_suspended_shop_orders_stay_pending(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test")
        for hours in (49, 500):
            with self.subTest(hours=hours):
                self._age(self.order, hours=hours)
                self.assertEqual(expire_pending_orders(), 0)
                self._assert_pending()

    def test_suspension_between_selection_and_lock_is_honoured(self) -> None:
        stale_ids = expiration._candidate_ids(timezone.now() - timedelta(hours=48))
        self.assertEqual(stale_ids, [self.order.pk])
        suspend_shop(self.seller, actor=None, reason="Course")
        with patch.object(expiration, "_candidate_ids", lambda cutoff: stale_ids):
            self.assertEqual(expire_pending_orders(), 0)
        self._assert_pending()

    def test_reactivation_restarts_a_full_delay(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test")
        self._age(self.order, hours=500)
        reactivate_shop(self.seller, actor=None, reason="Fin")
        self.assertEqual(expire_pending_orders(), 0)
        self.assertEqual(expire_pending_orders(now=timezone.now() + timedelta(hours=47)), 0)
        self._assert_pending()
        later = timezone.now() + timedelta(hours=49)
        self.assertEqual(expire_pending_orders(now=later), 1)
        self.assertEqual(expire_pending_orders(now=later), 0)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, OrderStatus.CANCELLED)
        self.assertEqual(self.product.stock_available, self.reserved_stock + 2)

    def test_old_reactivation_does_not_protect(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test")
        reactivate_shop(self.seller, actor=None, reason="Fin")
        AuditLog.objects.filter(action="shop.reactivated").update(timestamp=timezone.now() - timedelta(hours=49))
        self.assertEqual(expire_pending_orders(), 1)

    def test_other_shops_and_orders_without_sale_unchanged(self) -> None:
        orphan = Order.service_objects.create(customer_name="Sans vente", customer_phone="+22370000998")
        self._age(orphan, hours=49)
        suspend_shop(self.other_user.seller_profile, actor=None, reason="Autre boutique")
        self.assertEqual(expire_pending_orders(), 2)
