"""Boutique suspendue : exemptions precises (Distrib, partenaire), reglages et endpoints publics."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.test import Client, SimpleTestCase, override_settings
from django.urls import resolve, reverse

from accounts.middleware import (
    SUSPENDED_WRITE_MESSAGE,
    WRITE_ALLOWED_VIEWS,
    WRITE_BLOCKED_VIEWS,
)
from accounts.services.suspension import reactivate_shop, suspend_shop
from accounts.tests_suspension_readonly import SuspendedFixture
from delivery.models import Delivery
from distrib.models import ImportedProduct, ResellerPayout
from distrib.services import statements
from distrib.tests_catalog import make_wholesale
from distrib.tests_money import MoneyBase, aware
from orders.models import Order, OrderStatus
from partners.services.access_links import create_link
from partners.tests_models import make_partner
from partners.tests_public_documents import FACTICE
from products.models import Product
from subscriptions.models import SubscriptionPayment

PS = ResellerPayout.Status
SETTINGS_DIR = Path(settings.BASE_DIR) / "config" / "settings"


class DistribSuspendedShopTests(MoneyBase):
    """Q9 : l'IMPORT de produit est bloque pour une boutique suspendue ; le reste de /distrib/ non."""

    def setUp(self) -> None:
        super().setUp()
        cache.clear()
        self.statement, self.lines = self.week_statement(aware(2026, 10, 20, 9, 0))
        self.other_wp = make_wholesale(self.d, name="Autre produit")
        self.import_url = reverse("distrib:reseller_import", args=[self.invite.pk, self.other_wp.pk])
        self.client = Client()
        self.client.force_login(self.seller.user)

    def _counts(self):
        return ImportedProduct.objects.count(), Product.objects.count()

    def test_import_is_refused_for_a_suspended_shop_and_creates_nothing(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test import")
        before = self._counts()
        resp = self.client.post(self.import_url, {"retail_price": "4500"})
        self.assertEqual(resp.status_code, 403)
        self.assertIn("consultation seule", resp.content.decode())
        self.assertEqual(self._counts(), before)

    def test_same_import_works_once_the_shop_is_active(self) -> None:
        before = self._counts()
        resp = self.client.post(self.import_url, {"retail_price": "4500"})
        self.assertRedirects(resp, reverse("distrib:reseller_catalog", args=[self.invite.pk]))
        self.assertEqual(self._counts(), (before[0] + 1, before[1] + 1))

    def test_payout_answer_is_accepted_for_a_suspended_shop(self) -> None:
        payout = statements.declare_paid(self.statement, self.d.user, "OM1")
        suspend_shop(self.seller, actor=None, reason="Test versement")
        url = reverse("distrib:payout_answer", args=[payout.pk])
        resp = self.client.post(url, {"decision": "accept"})
        self.assertRedirects(resp, reverse("distrib:my_gains"))
        payout.refresh_from_db()
        self.assertEqual(payout.status, PS.ACCEPTED)

    def test_payout_contest_is_accepted_for_a_suspended_shop(self) -> None:
        payout = statements.declare_paid(self.statement, self.d.user, "OM2")
        suspend_shop(self.seller, actor=None, reason="Test versement")
        url = reverse("distrib:payout_answer", args=[payout.pk])
        resp = self.client.post(url, {"decision": "contest", "reason": "no_money"})
        self.assertRedirects(resp, reverse("distrib:my_gains"))
        payout.refresh_from_db()
        self.assertEqual(payout.status, PS.CONTESTED)

    def test_rest_of_distrib_stays_exempt(self) -> None:
        suspend_shop(self.seller, actor=None, reason="Test reste de Distrib")
        for name in ("distrib:receipt_banner",):
            self.assertNotEqual(self.client.get(reverse(name)).status_code, 403)
        # Le distributeur (compte sans boutique) n'est pas concerne.
        self.client.force_login(self.d.user)
        resp = self.client.post(reverse("distrib:statement_pay", args=[self.statement.pk]), {"om_reference": "OM3"})
        self.assertNotIn("consultation seule", resp.content.decode())

    def test_blocked_view_is_not_also_allowed(self) -> None:
        self.assertEqual(WRITE_BLOCKED_VIEWS, frozenset({"distrib:reseller_import"}))
        self.assertFalse(WRITE_BLOCKED_VIEWS & WRITE_ALLOWED_VIEWS)
        self.assertEqual(resolve(self.import_url).view_name, "distrib:reseller_import")


@override_settings(**FACTICE)
class PartnerAcceptanceSuspendedShopTests(SuspendedFixture):
    """Q10 : l'acceptation d'un document partenaire n'est jamais bloquee par la suspension."""

    def test_view_name_is_exempt(self) -> None:
        self.assertEqual(resolve("/partenaires/d/x/accepter/").view_name, "partner_doc_accept")
        self.assertIn("partner_doc_accept", WRITE_ALLOWED_VIEWS)

    def test_logged_in_suspended_seller_reaches_the_view(self) -> None:
        partner = make_partner(code="SUS0001", phone="+22360080001", name="Partenaire Suspendue")
        _, token = create_link(partner, "accept", days=30)
        resp = self.client.post(reverse("partner_doc_accept", args=[token]), {"signer_name": "X"})
        self.assertNotEqual(resp.status_code, 403)
        self.assertNotIn("consultation seule", resp.content.decode())


class MiddlewareEverywhereTests(SimpleTestCase):
    """2a : aucun fichier de reglages ne redefinit MIDDLEWARE sauf base.py et test.py."""

    def test_only_base_and_test_define_middleware(self) -> None:
        definers = {
            path.name
            for path in SETTINGS_DIR.glob("*.py")
            if re.search(r"^MIDDLEWARE\s*=", path.read_text(encoding="utf-8"), re.M)
        }
        self.assertEqual(definers, {"base.py", "test.py"})

    def test_both_lists_install_the_middleware(self) -> None:
        from config.settings import base, test

        name = "accounts.middleware.SuspendedShopReadOnlyMiddleware"
        for module in (base, test):
            with self.subTest(module=module.__name__):
                self.assertIn(name, module.MIDDLEWARE)

    def test_test_pg_inherits_the_test_list(self) -> None:
        source = (SETTINGS_DIR / "test_pg.py").read_text(encoding="utf-8")
        self.assertIn("from .test import *", source)


class ApiAuthenticationTests(SimpleTestCase):
    """2b : l'API n'a que l'authentification par session, que le middleware voit."""

    SESSION = "rest_framework.authentication.SessionAuthentication"

    def test_default_authentication_is_session_only(self) -> None:
        self.assertEqual(settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"], [self.SESSION])

    def test_no_token_or_jwt_app_and_no_override_in_settings_files(self) -> None:
        self.assertFalse([app for app in settings.INSTALLED_APPS if "authtoken" in app or "jwt" in app.lower()])
        for path in SETTINGS_DIR.glob("*.py"):
            if path.name in {"base.py", "test.py"}:
                continue
            with self.subTest(file=path.name):
                self.assertNotIn("DEFAULT_AUTHENTICATION_CLASSES", path.read_text(encoding="utf-8"))

    def test_only_anonymous_endpoints_opt_out_of_session_authentication(self) -> None:
        for url in ("/api/v1/orders/", "/api/v1/payments/initiate/", "/api/v1/payments/webhook/"):
            with self.subTest(url=url):
                cls = resolve(url).func.cls
                self.assertEqual(cls.authentication_classes, [])


class PublicEndpointsCarryNoSellerActionTests(SuspendedFixture):
    """2c : `api-v1-orders` et `payments-initiate` ne confirment aucune commande et ne paient aucun abonnement."""

    def test_orders_endpoint_only_creates_a_pending_order(self) -> None:
        own = self.order
        self.assertEqual(own.status, OrderStatus.PENDING)
        forged = self._order_body(
            client_request_id=str(uuid4()), quantity=1, phone="+15559990055",
            status="confirmed", order_id=own.pk, action="confirm", plan="pro", provider="orange",
        )
        reactivate_shop(self.seller, actor=None, reason="Boutique active pour l'achat")
        resp = self.client.post(reverse("api-v1-orders"), forged, content_type="application/json")
        self.assertEqual(resp.status_code, 201, resp.content)
        new = Order.service_objects.get(pk=resp.data["id"])
        own.refresh_from_db()
        self.assertEqual((new.status, own.status), (OrderStatus.PENDING, OrderStatus.PENDING))
        self.assertEqual(SubscriptionPayment.objects.count(), 0)

    def test_payments_endpoint_pays_an_order_only(self) -> None:
        own = self.order
        body = {
            "order_id": own.pk, "phone": own.customer_phone, "provider": "orange_money",
            "client_reference": str(uuid4()), "plan": "pro", "amount": 5000, "action": "confirm",
        }
        resp = self.client.post(reverse("payments-initiate"), body, content_type="application/json")
        self.assertEqual(resp.status_code, 201, resp.content)
        own.refresh_from_db()
        self.assertEqual(own.status, OrderStatus.PENDING)
        self.assertEqual(Delivery.objects.get(order_id=own.pk).status, self.delivery.status)
        self.assertEqual(SubscriptionPayment.objects.count(), 0)
        self.assertNotIn("plan", resp.json())

    def test_subscription_purchase_and_order_confirmation_stay_refused(self) -> None:
        checkout = self.client.post(reverse("subscriptions:checkout", args=["pro"]), {"phone": "70000000"})
        confirm = self.client.post(reverse("orders:seller_order_advance_status", args=[self.order.pk]))
        for resp in (checkout, confirm):
            self.assertEqual(resp.status_code, 403)
            self.assertIn("consultation seule", resp.content.decode())


class SuspendedMessageEncodingTests(SimpleTestCase):
    """3 : le message garde ses accents, dans le code comme a l'ecran."""

    EXPECTED = (
        "Boutique suspendue : consultation seule. Aucune modification n'est possible. "
        "Contactez l'équipe HayaFlash : contact@hayaflash.com"
    )

    def test_message_text_and_source_file_are_utf8_with_accents(self) -> None:
        self.assertEqual(SUSPENDED_WRITE_MESSAGE, self.EXPECTED)
        source = (Path(settings.BASE_DIR) / "accounts" / "middleware.py").read_bytes()
        self.assertIn("équipe".encode("utf-8"), source)
        source.decode("utf-8")
