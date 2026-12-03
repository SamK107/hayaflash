"""C11 (Q7) : action d'admin « Annuler et liberer le stock » pour une commande en attente."""

from __future__ import annotations

from datetime import timedelta

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile
from core.models import AuditLog
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order, OrderStatus
from orders.services.admin_cancel import AdminCancelError, cancel_pending_order
from orders.services.create_order import create_order
from orders.services.expiration import expire_pending_orders
from products.models import Product, StockMovement
from products.services.crud import attach_product_to_sale, create_product

User = get_user_model()


class AdminCancelBase(TestCase):
    def setUp(self):
        owner = User.objects.create_user(phone="+22370008800", password="x-Pass-2026", display_name="Vendeuse")
        self.seller = SellerProfile.objects.create(user=owner, business_name="Boutique Q7")
        self.admin_user = User.objects.create_superuser(phone="+22370008801", password="x-Pass-2026", display_name="Admin")
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=self.seller, title="Vente Q7", start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1), status=FlashSaleStatus.LIVE,
        )
        self.product = create_product(owner=self.seller, name="Sac", price=5000, stock=10)
        attach_product_to_sale(flash_sale=self.sale, product=self.product)
        self.order = create_order({
            "flash_sale_id": self.sale.pk, "customer_name": "Awa", "customer_phone": "+22376000001",
            "client_request_id": "q7-1", "items": [{"product_id": self.product.pk, "quantity": 3}],
            "delivery": {"address_text": "ACI 2000, rue 305", "geo_method": "manual"},
        })

    def stock(self):
        return Product.objects.get(pk=self.product.pk).stock_available

    def releases(self):
        return StockMovement.objects.filter(order=self.order, movement_type=StockMovement.MovementType.RELEASE)

    def status(self):
        return Order.service_objects.get(pk=self.order.pk).status


class CancelServiceTests(AdminCancelBase):
    def test_cancels_returns_stock_and_logs(self):
        self.assertEqual(self.stock(), 7)
        released = cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Doublon", ip="127.0.0.1")
        self.assertEqual(released, {self.product.pk: 3})
        self.assertEqual(self.status(), OrderStatus.CANCELLED)
        self.assertEqual(self.stock(), 10)
        self.assertEqual(self.releases().count(), 1)
        entry = AuditLog.objects.get(action="order.cancelled_by_admin")
        self.assertEqual((entry.entity_type, entry.entity_id, entry.actor), ("Order", self.order.pk, self.admin_user))
        self.assertEqual(entry.metadata["reason"], "Doublon")
        self.assertEqual(entry.metadata["stock_released"], {str(self.product.pk): 3})

    def test_second_call_refused_without_double_return(self):
        cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Doublon")
        with self.assertRaises(AdminCancelError):
            cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Encore")
        self.assertEqual(self.stock(), 10)
        self.assertEqual(self.releases().count(), 1)

    def test_reason_required_and_bounded(self):
        for reason in ("", "   ", "x" * 301):
            with self.assertRaises(AdminCancelError):
                cancel_pending_order(self.order.pk, actor=self.admin_user, reason=reason)
        self.assertEqual((self.status(), self.stock()), (OrderStatus.PENDING, 7))
        self.assertFalse(AuditLog.objects.filter(action="order.cancelled_by_admin").exists())

    def test_only_pending_orders(self):
        for status in (OrderStatus.CONFIRMED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED, OrderStatus.CANCELLED):
            Order.service_objects.filter(pk=self.order.pk).update(status=status)
            with self.assertRaises(AdminCancelError):
                cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Test")
        self.assertEqual(self.stock(), 7)

    def test_expiry_after_cancel_returns_nothing_more(self):
        cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Doublon")
        self.assertEqual(expire_pending_orders(now=timezone.now() + timedelta(hours=49)), 0)
        self.assertEqual(self.stock(), 10)

    def test_cancel_after_expiry_refused(self):
        self.assertEqual(expire_pending_orders(now=timezone.now() + timedelta(hours=49)), 1)
        with self.assertRaises(AdminCancelError):
            cancel_pending_order(self.order.pk, actor=self.admin_user, reason="Trop tard")
        self.assertEqual(self.stock(), 10)
        self.assertEqual(self.releases().count(), 1)


class CancelAdminActionTests(AdminCancelBase):
    url = property(lambda self: reverse("admin:orders_order_changelist"))

    def _login(self, user):
        self.client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")

    def _post(self, **extra):
        return self.client.post(self.url, {"action": "cancel_and_release_stock", "_selected_action": [self.order.pk], **extra})

    def test_action_asks_for_a_reason_then_applies(self):
        self._login(self.admin_user)
        page = self._post()
        self.assertContains(page, "Motif")
        self.assertContains(page, "Annuler et libérer le stock")
        self.assertEqual(self.status(), OrderStatus.PENDING)
        self._post(apply="1", reason="")
        self.assertEqual(self.status(), OrderStatus.PENDING)
        response = self._post(apply="1", reason="Commande en double")
        self.assertEqual(response.status_code, 302)
        self.assertEqual((self.status(), self.stock()), (OrderStatus.CANCELLED, 10))
        self._post(apply="1", reason="Commande en double")
        self.assertEqual(self.stock(), 10)

    def test_view_only_staff_does_not_get_the_action(self):
        staff = User.objects.create_user(phone="+22370008802", password="x-Pass-2026", display_name="Lecteur", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_order", content_type__app_label="orders"))
        request = RequestFactory().get(self.url)
        request.user = User.objects.get(pk=staff.pk)
        self.assertNotIn("cancel_and_release_stock", admin.site._registry[Order].get_actions(request))
