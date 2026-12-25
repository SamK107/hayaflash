"""Boutique suspendue : lecture seule. Toute ecriture est refusee, sauf les exemptions."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from django.core.cache import cache
from django.test import Client, SimpleTestCase
from django.urls import resolve, reverse
from django.utils import timezone

from accounts.models import SellerProfile, User
from accounts.services.suspension import reactivate_shop, suspend_shop
from delivery.models import Delivery
from delivery.tests import DeliveryTestFixture
from flash_sales.models import FlashSale, FlashSaleStatus, SaleInterest
from orders.models import Order
from products.models import FlashSaleProduct, Product
from subscriptions.models import SubscriptionPayment


class SuspendedFixture(DeliveryTestFixture):
    """Commandes passees AVANT la suspension, puis vendeuse connectee."""

    def setUp(self) -> None:
        super().setUp()
        cache.clear()
        self.order = self._place("Client X", "+15559990002")
        self.delivery = Delivery.objects.get(order_id=self.order.pk)
        suspend_shop(self.seller, actor=None, reason="Test lecture seule")
        self.client = Client()
        self.client.force_login(self.seller_user)

    def _place(self, name: str, phone: str) -> Order:
        body = self._order_body(name=name, phone=phone, client_request_id=str(uuid4()), quantity=1)
        resp = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(resp.status_code, 201, resp.content)
        return Order.service_objects.get(pk=resp.data["id"])

    def _writes(self):
        o, d, s, p = self.order.pk, self.delivery.pk, self.sale.pk, self.product.pk
        delivery_url = reverse("orders:seller_delivery_action", args=[d])
        api = {"flash_sale_pk": s}
        yield "confirmer commande", "post", reverse("orders:seller_order_advance_status", args=[o]), {}
        yield "annuler commande", "post", reverse("orders:seller_order_cancel", args=[o]), {}
        yield "débloquer numéro", "post", reverse("orders:seller_unblock_phone", args=[o]), {}
        yield "confirmer en lot", "post", reverse("orders:bulk_confirm_orders"), {"order_ids": [o]}
        yield "livrer en lot", "post", reverse("orders:bulk_mark_delivered"), {}
        for action in ("confirm", "start_delivery", "mark_delivered", "mark_failed"):
            data = {"action": action, "assigned_to": "Ali", "cod_collected": "true"}
            yield f"livraison {action}", "post", delivery_url, data
        yield "API livraison", "patch", reverse("api-v1-delivery-advance", args=[d]), {"action": "confirm"}
        yield "créer vente", "post", reverse("flash_sales:create"), {}
        for name in ("edit", "open", "close", "cancel", "clone", "interests_reset"):
            yield f"vente {name}", "post", reverse(f"flash_sales:{name}", args=[s]), {}
        yield "inscrite contactée", "post", reverse("flash_sales:interest_contacted"), {}
        yield "créer produit", "post", reverse("products:create", args=[s]), {}
        yield "modifier produit", "post", reverse("products:edit", args=[s, p]), {}
        for name in ("bulk-update", "duplicate-from", "preview-images", "add-image", "assign-image",
                     "archive-product", "delete-product"):
            yield f"API produits {name}", "post", reverse(f"flashsaleproduct-{name}", kwargs=api), {}
        yield "profil", "post", reverse("seller_profile"), {"business_name": "Autre nom"}
        yield "paiement abonnement", "post", reverse("subscriptions:checkout", args=["pro"]), {"phone": "70000000"}
        yield "import distrib", "post", reverse("distrib:reseller_import", args=[1, 1]), {}

    def _send(self, method, url, data, **extra):
        if method == "patch":
            extra["content_type"] = "application/json"
        return getattr(self.client, method)(url, data, **extra)

    def _snapshot(self):
        return (
            list(Order.service_objects.order_by("pk").values_list("pk", "status")),
            list(Delivery.objects.order_by("pk").values_list("pk", "status", "assigned_to", "cod_collected")),
            list(FlashSale.objects.order_by("pk").values_list("pk", "title", "status", "start_time", "end_time")),
            list(Product.objects.order_by("pk").values_list("pk", "name", "price", "stock_available", "is_active")),
            list(SellerProfile.objects.order_by("pk").values_list("pk", "business_name")),
            SubscriptionPayment.objects.count(),
            SaleInterest.objects.count(),
            FlashSaleProduct.objects.count(),
        )


class SuspendedWritesRefusedTests(SuspendedFixture):
    def test_every_write_is_refused_and_changes_nothing(self) -> None:
        before = self._snapshot()
        for label, method, url, data in self._writes():
            with self.subTest(action=label):
                resp = self._send(method, url, data)
                self.assertEqual(resp.status_code, 403)
                self.assertIn("consultation seule", resp.content.decode())
                self.assertEqual(self._snapshot(), before)

    def test_refusal_shapes(self) -> None:
        from accounts.middleware import SUSPENDED_WRITE_MESSAGE

        url = reverse("orders:seller_order_cancel", args=[self.order.pk])
        htmx = self.client.post(url, HTTP_HX_REQUEST="true")
        self.assertEqual(htmx.content.decode(), SUSPENDED_WRITE_MESSAGE)
        api = self._send("patch", reverse("api-v1-delivery-advance", args=[self.delivery.pk]), {"action": "confirm"})
        self.assertEqual(api.json(), {"detail": SUSPENDED_WRITE_MESSAGE})
        page = self.client.post(url)
        self.assertEqual(page.status_code, 403)
        self.assertTemplateUsed(page, "seller/shop_suspended.html")


class SuspendedExemptionsTests(SuspendedFixture):
    def test_suspended_seller_can_still_order_as_buyer(self) -> None:
        other = self.other_user.seller_profile
        now = timezone.now()
        sale = FlashSale.objects.create(
            title="Autre", owner=other, status=FlashSaleStatus.LIVE,
            start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1),
        )
        product = Product.objects.create(owner=other, name="Sac", stock_available=5, stock_initial=5, price=1000)
        FlashSaleProduct.objects.create(flash_sale=sale, product=product)
        body = self._order_body(flash_sale_id=sale.pk, product_id=product.pk, quantity=1, phone="+15559990077")
        resp = self.client.post(reverse("api-v1-orders"), body, content_type="application/json")
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_password_change_allowed(self) -> None:
        resp = self.client.post(reverse("seller_settings"), {
            "action": "change_password", "current_password": "x",
            "new_password": "Nouveau-Secret-2026", "confirm_password": "Nouveau-Secret-2026",
        })
        self.assertEqual(resp.status_code, 302)
        self.seller_user.refresh_from_db()
        self.assertTrue(self.seller_user.check_password("Nouveau-Secret-2026"))

    def test_logout_and_login_allowed(self) -> None:
        self.assertNotEqual(self.client.post(reverse("logout")).status_code, 403)
        self.client.force_login(self.seller_user)
        self.assertNotEqual(self.client.post(reverse("login"), {}).status_code, 403)

    def test_orange_webhooks_allowed(self) -> None:
        for name in ("billing_callback_orange", "subscriptions:payment_callback"):
            with self.subTest(view=name):
                resp = self.client.post(reverse(name), {"notif_token": "inconnu"}, content_type="application/json")
                self.assertEqual(resp.status_code, 200)

    def test_distrib_is_exempt_except_product_import(self) -> None:
        # Le détail (import refusé, réponse à un versement acceptée) : tests_suspension_exemptions.py.
        resp = self.client.post(reverse("distrib:statement_pay", args=[1]), {"om_reference": "OM1"})
        self.assertNotIn("consultation seule", resp.content.decode())

    def test_active_shop_and_staff_untouched(self) -> None:
        url = reverse("orders:seller_order_cancel", args=[self.order.pk])
        staff = User.objects.create_user(phone="+15550009999", password="x", display_name="Equipe", is_staff=True)
        SellerProfile.objects.create(user=staff, is_active=False)
        self.client.force_login(staff)
        self.assertNotIn("consultation seule", self.client.post(url).content.decode())
        reactivate_shop(self.seller, actor=None, reason="Fin de test")
        self.client.force_login(self.seller_user)
        self.assertEqual(self.client.post(url).status_code, 200)

    def test_allowlist_names_exist_and_exclude_seller_writes(self) -> None:
        from accounts.middleware import WRITE_ALLOWED_NAMESPACES, WRITE_ALLOWED_VIEWS

        args = {"flash_sale_interest": ["x"], "shop_report": ["x"], "partner_doc_accept": ["x"],
                "order_confirmation_confirm": ["x"], "order_confirmation_decline": ["x"]}
        for name in WRITE_ALLOWED_VIEWS:
            with self.subTest(name=name):
                reverse(name, args=args.get(name, []))
        self.assertEqual(WRITE_ALLOWED_NAMESPACES, frozenset({"distrib"}))
        written = {resolve(url).view_name for _, _, url, _ in self._writes()}
        self.assertFalse(written & WRITE_ALLOWED_VIEWS)


class MiddlewareInstalledTests(SimpleTestCase):
    """Les reglages de test ont leur propre liste : verifier celle de la production (base.py)."""

    def test_installed_in_base_settings_after_authentication(self) -> None:
        from config.settings import base

        names = list(base.MIDDLEWARE)
        mine = names.index("accounts.middleware.SuspendedShopReadOnlyMiddleware")
        self.assertGreater(mine, names.index("django.contrib.auth.middleware.AuthenticationMiddleware"))
        self.assertGreater(mine, names.index("django.contrib.messages.middleware.MessageMiddleware"))


class SuspendedReadAccessTests(SuspendedFixture):
    """Consultation : memes donnees, aucun bouton d'action."""

    FORBIDDEN_MARKUP = (
        "advance-status/", "/cancel/", "unblock-phone/", 'name="action"', '"action": "mark_', "Fermer la vente",
    )

    def setUp(self) -> None:
        super().setUp()
        # Une commande confirmee AVANT suspension : une boutique active a des boutons de livraison.
        reactivate_shop(self.seller, actor=None, reason="Preparation")
        self.confirmed = self._place("Client Y", "+15559990003")
        url = reverse("orders:seller_order_advance_status", args=[self.confirmed.pk])
        self.assertEqual(self.client.post(url).status_code, 200)
        suspend_shop(self.seller, actor=None, reason="Test lecture")

    def _screens(self) -> dict[str, str]:
        q = f"?flash_sale_id={self.sale.pk}"
        return {
            "commandes": reverse("orders:seller_dashboard"),
            "commandes : indicateurs": reverse("orders:seller_dashboard_kpi"),
            "commandes : liste": reverse("orders:seller_dashboard_orders"),
            "livraisons": reverse("orders:seller_deliveries_dashboard") + q,
            "livraisons : résumé": reverse("orders:seller_deliveries_summary") + q,
            "livraisons : liste": reverse("orders:seller_deliveries_list") + q,
            "export CSV": reverse("orders:export_orders_csv", args=[self.sale.pk]),
        }

    def _get(self, url):
        cache.clear()
        return self.client.get(url)

    def test_pages_and_partials_are_readable(self) -> None:
        # La page « livraisons » ne contient pas les lignes : HTMX charge le fragment.
        with_customer = {"commandes", "commandes : liste", "livraisons : liste", "export CSV"}
        for label, url in self._screens().items():
            with self.subTest(screen=label):
                resp = self._get(url)
                self.assertEqual(resp.status_code, 200)
                if label in with_customer:
                    self.assertContains(resp, "Client X")

    def test_no_action_button_in_read_only(self) -> None:
        for label, url in self._screens().items():
            resp = self._get(url)
            html = resp.content.decode()
            for markup in self.FORBIDDEN_MARKUP:
                with self.subTest(screen=label, markup=markup):
                    self.assertEqual(resp.status_code, 200)
                    self.assertNotIn(markup, html)

    def test_unblock_button_hidden_but_warning_kept(self) -> None:
        from django.template.loader import render_to_string

        from orders.services.dashboard import as_read_only_order_row, get_order_row_context

        row = {**get_order_row_context(self.seller_user, self.order.pk), "phone_blocked": True}
        html = render_to_string("orders/partials/order_row.html", {"row": as_read_only_order_row(row)})
        self.assertIn("Numéro bloqué", html)
        self.assertNotIn("Débloquer ce numéro", html)

    def test_active_shop_still_has_buttons(self) -> None:
        reactivate_shop(self.seller, actor=None, reason="Fin")
        self.assertContains(self._get(self._screens()["commandes : liste"]), "advance-status/")
        self.assertContains(self._get(self._screens()["livraisons : liste"]), 'value="start_delivery"')

    def test_delivery_api_list_still_readable(self) -> None:
        resp = self._get(reverse("api-v1-delivery-list") + f"?flash_sale_id={self.sale.pk}")
        self.assertEqual(resp.status_code, 200)

    def test_foreign_data_stays_hidden(self) -> None:
        other = self.other_user.seller_profile
        sale = FlashSale.objects.create(
            title="Etrangere", owner=other, status=FlashSaleStatus.LIVE,
            start_time=timezone.now() - timedelta(hours=1), end_time=timezone.now() + timedelta(hours=1),
        )
        Order.service_objects.create(flash_sale=sale, customer_name="Intrus", customer_phone="+22370000999")
        export = self._get(reverse("orders:export_orders_csv", args=[sale.pk]))
        self.assertEqual(export.status_code, 404)
        listing = self._get(reverse("orders:seller_deliveries_list") + f"?flash_sale_id={sale.pk}")
        self.assertEqual(listing.status_code, 403)
        self.assertNotContains(self._get(reverse("orders:seller_dashboard")), "Intrus")

    def test_banner_context_processor_in_base_settings(self) -> None:
        from config.settings import base

        processors = base.TEMPLATES[0]["OPTIONS"]["context_processors"]
        self.assertIn("core.context_processors.shop_suspension", processors)

