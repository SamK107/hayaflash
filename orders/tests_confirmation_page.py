"""SPEC_06 F1.3 / F1.4 : page publique /c/<jeton>/, confirmation, annulation, echeance."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.services.suspension import suspend_shop
from core.logging_mask import mask_private_tokens
from core.models import AuditLog
from core.tests_avertissement_paiement import WARNING
from delivery.services.delivery import advance_delivery
from distrib.tests_models import make_seller
from orders.models import Order, OrderStatus, UnhonoredOrder
from orders.services.client_confirmation import expire_client_confirmations
from orders.testing_confirmation import (
    CLIENT_ADDRESS,
    CLIENT_NAME,
    CLIENT_PHONE,
    make_distrib_product,
    make_sale,
    place_order,
)
from products.models import StockMovement

ON = override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False)
CONFIRM_LABEL = "Oui, je confirme ma commande"


class ConfirmationBase(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.seller.delivery_zones = "Bamako, Kati"
        self.seller.save()
        self.sale, self.product = make_sale(self.seller)
        self.client = Client()

    def order(self) -> Order:
        return place_order(self.sale, self.product, quantity=2)

    def url(self, order, name="order_confirmation") -> str:
        return reverse(name, args=[order.client_confirmation_token])

    def post(self, order, name):
        return self.client.post(self.url(order, name))

    def reload(self, order) -> Order:
        return Order.service_objects.get(pk=order.pk)

    def stock(self) -> int:
        self.product.refresh_from_db()
        return self.product.stock_available

    def seller_action(self, order, action, **payload):
        advance_delivery(user=self.seller.user, delivery_id=order.delivery.pk, action=action, payload=payload)


@ON
class ConfirmationPageTests(ConfirmationBase):
    def test_page_shows_the_order_without_the_client_phone_or_address(self) -> None:
        resp = self.client.get(self.url(self.order()))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        for expected in ("Sac wax", "Bamako, Kati", CONFIRM_LABEL, "Annuler ma commande", "FCFA"):
            self.assertIn(expected, body)
        for private in (CLIENT_NAME, "66554433", "66 55 44 33", CLIENT_ADDRESS, "Hamdallaye"):
            self.assertNotIn(private, body)

    def test_page_is_private_and_carries_the_payment_warning(self) -> None:
        order = self.order()
        resp = self.client.get(self.url(order))
        self.assertContains(resp, 'name="robots" content="noindex')
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertIn("noindex", resp["X-Robots-Tag"])
        self.assertContains(resp, WARNING, count=1)
        self.assertNotContains(resp, 'rel="canonical"')
        self.assertNotContains(resp, "og:url")
        self.assertContains(resp, "manifest-buyer.json")

    def test_main_button_is_not_red(self) -> None:
        body = self.client.get(self.url(self.order())).content.decode()
        button = body.split(CONFIRM_LABEL)[0].rsplit("<button", 1)[1]
        self.assertIn("bg-green", button)
        for red in ("bg-primary", "bg-red"):
            self.assertNotIn(red, button)

    def test_distrib_page_shows_the_distributor_number_only(self) -> None:
        _, _, sale, product = make_distrib_product(om="+22376000009", reseller_phone="+22370000002")
        resp = self.client.get(self.url(place_order(sale, product)))
        self.assertContains(resp, "+223 76 00 00 09")
        self.assertNotContains(resp, "70 00 00 02")
        self.assertNotContains(resp, "70000002")

    def test_distrib_without_number_shows_none(self) -> None:
        _, _, sale, product = make_distrib_product(om="", reseller_phone="+22370000002")
        resp = self.client.get(self.url(place_order(sale, product)))
        self.assertNotContains(resp, "70 00 00 02")
        self.assertContains(resp, "La boutique te contactera pour le paiement")

    def test_confirm(self) -> None:
        order = self.order()
        resp = self.post(order, "order_confirmation_confirm")
        self.assertRedirects(resp, self.url(order))
        order = self.reload(order)
        self.assertEqual(order.client_confirmation, "confirmed")
        self.assertIsNotNone(order.client_confirmed_at)
        self.assertEqual(order.status, OrderStatus.PENDING)  # R-C1
        page = self.client.get(self.url(order))
        self.assertContains(page, "Commande confirmée le")
        self.assertNotContains(page, CONFIRM_LABEL)
        self.assertNotContains(page, "Annuler ma commande")
        first = order.client_confirmed_at
        self.post(order, "order_confirmation_confirm")
        self.assertEqual(self.reload(order).client_confirmed_at, first)

    def test_confirm_after_the_seller_confirmed_the_stock(self) -> None:
        order = self.order()
        self.seller_action(order, "confirm")
        self.post(order, "order_confirmation_confirm")
        order = self.reload(order)
        self.assertEqual((order.client_confirmation, order.status), ("confirmed", OrderStatus.CONFIRMED))

    def test_late_confirmation_of_an_open_order_is_accepted(self) -> None:
        order = self.order()
        expire_client_confirmations(now=order.client_confirmation_deadline + timedelta(seconds=1))
        self.post(order, "order_confirmation_confirm")
        self.assertEqual(self.reload(order).client_confirmation, "confirmed")

    def test_decline_releases_the_stock_once_and_does_not_count_as_unhonored(self) -> None:
        order = self.order()
        self.assertEqual(self.stock(), 3)
        self.assertRedirects(self.post(order, "order_confirmation_decline"), self.url(order))
        self.post(order, "order_confirmation_decline")
        order = self.reload(order)
        self.assertEqual((order.client_confirmation, order.status), ("declined", OrderStatus.CANCELLED))
        self.assertEqual(self.stock(), 5)
        self.assertEqual(
            StockMovement.objects.filter(order=order, movement_type=StockMovement.MovementType.RELEASE).count(), 1
        )
        self.assertEqual(AuditLog.objects.filter(action="order.cancelled_by_client").count(), 1)
        self.assertEqual(UnhonoredOrder.objects.count(), 0)
        self.assertContains(self.client.get(self.url(order)), "annulée")

    def test_decline_refused_once_delivery_has_started(self) -> None:
        order = self.order()
        self.seller_action(order, "confirm")
        self.seller_action(order, "start_delivery", assigned_to="Moussa")
        resp = self.post(order, "order_confirmation_decline")
        self.assertContains(resp, "ne peut plus être annulée", status_code=409)
        self.assertContains(resp, "La boutique te contactera pour le paiement", status_code=409)
        self.assertNotContains(resp, "70 00 00 01", status_code=409)
        order = self.reload(order)
        self.assertEqual((order.client_confirmation, order.status), ("awaiting", OrderStatus.OUT_FOR_DELIVERY))
        self.assertEqual(self.stock(), 3)

    def test_decline_refused_after_the_client_confirmed(self) -> None:
        order = self.order()
        self.post(order, "order_confirmation_confirm")
        self.assertEqual(self.post(order, "order_confirmation_decline").status_code, 409)
        self.assertEqual(self.reload(order).status, OrderStatus.PENDING)

    def test_confirm_has_no_effect_on_a_cancelled_order(self) -> None:
        order = self.order()
        self.seller_action(order, "cancel")
        self.post(order, "order_confirmation_confirm")
        self.assertEqual(self.reload(order).client_confirmation, "awaiting")
        page = self.client.get(self.url(order))
        self.assertContains(page, "Cette commande est annulée")
        self.assertNotContains(page, CONFIRM_LABEL)

    def test_unknown_token_is_404(self) -> None:
        self.assertEqual(self.client.get("/c/inconnu/").status_code, 404)

    def test_get_never_changes_anything(self) -> None:
        order = self.order()
        self.assertEqual(self.client.get(self.url(order, "order_confirmation_confirm")).status_code, 405)
        self.assertEqual(self.client.get(self.url(order, "order_confirmation_decline")).status_code, 405)

    def test_post_requires_the_csrf_token(self) -> None:
        order = self.order()
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(self.url(order, "order_confirmation_confirm")).status_code, 403)
        page = strict.get(self.url(order))
        token = page.content.decode().split('name="csrfmiddlewaretoken" value="')[1].split('"')[0]
        resp = strict.post(self.url(order, "order_confirmation_confirm"), {"csrfmiddlewaretoken": token})
        self.assertEqual(resp.status_code, 302)

    def test_a_suspended_shop_does_not_block_its_client(self) -> None:
        order = self.order()
        suspend_shop(self.seller, actor=None, reason="Test")
        other = make_seller("+22370000055", "Autre")
        suspend_shop(other, actor=None, reason="Test")
        self.client.force_login(other.user)  # une vendeuse suspendue qui achete ailleurs
        self.assertEqual(self.post(order, "order_confirmation_confirm").status_code, 302)
        self.assertEqual(self.reload(order).client_confirmation, "confirmed")

    def test_a_suspended_seller_cannot_use_the_client_link_of_her_own_shop(self) -> None:
        order = self.order()
        suspend_shop(self.seller, actor=None, reason="Test")
        self.client.force_login(self.seller.user)
        self.assertEqual(self.post(order, "order_confirmation_decline").status_code, 403)
        self.assertEqual(self.reload(order).status, OrderStatus.PENDING)

    @override_settings(RATELIMIT_ENABLE=True, RATELIMIT_CONFIRMATION_IP=(2, 60))
    def test_rate_limit(self) -> None:
        url = self.url(self.order())
        self.assertEqual([self.client.get(url).status_code for _ in range(3)], [200, 200, 429])


@ON
class ExpiryTests(ConfirmationBase):
    def due(self, order):
        return order.client_confirmation_deadline + timedelta(seconds=1)

    def test_not_due_yet(self) -> None:
        order = self.order()
        self.assertEqual(expire_client_confirmations(now=timezone.now()), 0)
        self.assertEqual(self.reload(order).client_confirmation, "awaiting")

    def test_expiry_without_cancellation(self) -> None:
        order = self.order()
        self.assertEqual(expire_client_confirmations(now=self.due(order)), 1)
        order = self.reload(order)
        self.assertEqual((order.client_confirmation, order.status), ("expired", OrderStatus.PENDING))
        self.assertEqual(self.stock(), 3)
        self.assertEqual(UnhonoredOrder.objects.count(), 0)

    @override_settings(CLIENT_CONFIRMATION_AUTO_CANCEL=True)
    def test_expiry_with_cancellation(self) -> None:
        order = self.order()
        expire_client_confirmations(now=self.due(order))
        expire_client_confirmations(now=self.due(order))
        order = self.reload(order)
        self.assertEqual((order.client_confirmation, order.status), ("expired", OrderStatus.CANCELLED))
        self.assertEqual(self.stock(), 5)
        self.assertEqual(UnhonoredOrder.objects.count(), 0)

    @override_settings(CLIENT_CONFIRMATION_AUTO_CANCEL=True)
    def test_no_cancellation_for_a_suspended_shop_or_a_started_delivery(self) -> None:
        started = self.order()
        self.seller_action(started, "confirm")
        self.seller_action(started, "start_delivery", assigned_to="Moussa")
        other = make_seller("+22370000055", "Autre")
        sale, product = make_sale(other)
        suspended = place_order(sale, product)
        suspend_shop(other, actor=None, reason="Test")
        expire_client_confirmations(now=self.due(suspended))
        self.assertEqual(self.reload(started).status, OrderStatus.OUT_FOR_DELIVERY)
        suspended = self.reload(suspended)
        self.assertEqual((suspended.client_confirmation, suspended.status), ("expired", OrderStatus.PENDING))

    def test_confirmed_orders_never_expire(self) -> None:
        order = self.order()
        self.post(order, "order_confirmation_confirm")
        self.assertEqual(expire_client_confirmations(now=self.due(order)), 0)

    def test_nothing_happens_when_the_flag_is_off(self) -> None:
        order = self.order()
        with override_settings(CLIENT_CONFIRMATION_ENABLED=False):
            self.assertEqual(expire_client_confirmations(now=self.due(order)), 0)
        self.assertEqual(self.reload(order).client_confirmation, "awaiting")

    def test_task_is_scheduled(self) -> None:
        from config.settings import base
        from orders.tasks import expire_client_confirmations_task

        tasks = {entry["task"] for entry in base.CELERY_BEAT_SCHEDULE.values()}
        self.assertIn(expire_client_confirmations_task.name, tasks)


class EntryPointTests(ConfirmationBase):
    def order_page(self):
        url = reverse("client_order") + f"?flash_sale_id={self.sale.pk}&product_id={self.product.pk}"
        return self.client.get(url)

    def api_order(self):
        body = {
            "flash_sale_id": self.sale.pk,
            "product_id": self.product.pk,
            "name": CLIENT_NAME,
            "phone": CLIENT_PHONE,
            "quantity": 1,
            "address_text": CLIENT_ADDRESS,
            "client_request_id": str(uuid4()),
        }
        return APIClient().post("/api/v1/orders/", body, format="json")

    @ON
    def test_api_returns_the_confirmation_link(self) -> None:
        resp = self.api_order()
        order = Order.service_objects.get(pk=resp.json()["id"])
        self.assertEqual(resp.json()["confirmation_url"], f"http://testserver/c/{order.client_confirmation_token}/")

    def test_api_unchanged_when_the_flag_is_off(self) -> None:
        resp = self.api_order()
        self.assertEqual(resp.status_code, 201)
        self.assertNotIn("confirmation_url", resp.json())

    @ON
    def test_order_page_offers_confirmation_after_the_order(self) -> None:
        resp = self.order_page()
        self.assertContains(resp, CONFIRM_LABEL)
        self.assertContains(resp, "Garde ce lien")
        self.assertContains(resp, 'name="csrfmiddlewaretoken"')

    def test_order_page_and_routes_unchanged_when_the_flag_is_off(self) -> None:
        with ON:
            order = self.order()
        self.assertNotContains(self.order_page(), CONFIRM_LABEL)
        self.assertNotContains(self.order_page(), "Garde ce lien")
        self.assertEqual(self.client.get(self.url(order)).status_code, 404)
        self.assertEqual(self.post(order, "order_confirmation_confirm").status_code, 404)
        self.assertEqual(self.post(order, "order_confirmation_decline").status_code, 404)
        self.assertEqual(self.reload(order).status, OrderStatus.PENDING)


class TokenLogMaskTests(SimpleTestCase):
    TOKEN = "k3J9xQ2mVn8LpR5tYw7ZaB4cD6eFgH1iJ0uOs-_AbCd"

    def test_the_token_is_masked(self) -> None:
        for raw in (
            f"/c/{self.TOKEN}/",
            f"POST /c/{self.TOKEN}/confirmer/ HTTP/1.1",
            f"https://hayaflash.com/c/{self.TOKEN}/",
        ):
            self.assertNotIn(self.TOKEN[:12], mask_private_tokens(raw), raw)
        self.assertEqual(mask_private_tokens(f"/c/{self.TOKEN}/annuler/"), "/c/***/annuler/")

    def test_short_segments_are_untouched(self) -> None:
        for raw in ("/static/img/c/logo.png", "/f/ma-vente/", "/c/"):
            self.assertEqual(mask_private_tokens(raw), raw)

    def test_container_nginx_masks_the_confirmation_path(self) -> None:
        conf = (Path(settings.BASE_DIR) / "infra" / "nginx" / "prod.conf").read_text(encoding="utf-8")
        self.assertIn("(?<hf_cpfx>/c/)", conf)
        self.assertIn("(?<hf_crpfx>.*?/c/)", conf)
        self.assertIn("location ^~ /c/", conf)


@ON
class ConfirmationProgressTests(ConfirmationBase):
    """La page de la cliente suit la commande et ramene a la boutique."""

    def page(self, order):
        return self.client.get(self.url(order))

    def test_open_sale_leads_back_to_the_sale_and_offers_the_shop(self) -> None:
        order = self.order()
        resp = self.page(order)
        self.assertContains(resp, "Continuer mes achats")
        self.assertContains(resp, reverse("public_flash_sale", args=[order.flash_sale.public_slug]))
        self.assertContains(resp, reverse("public_seller", args=[self.seller.public_slug]))

    def test_closed_sale_only_offers_the_shop(self) -> None:
        order = self.order()
        type(order.flash_sale).objects.filter(pk=order.flash_sale_id).update(
            end_time=timezone.now() - timedelta(minutes=1)
        )
        resp = self.page(order)
        self.assertNotContains(resp, "Continuer mes achats")
        self.assertContains(resp, "Voir la boutique")

    def test_follows_preparation_and_delivery(self) -> None:
        order = self.order()
        self.assertContains(self.page(order), "La boutique a reçu ta commande")
        self.seller_action(order, "confirm")
        self.assertContains(self.page(order), "La boutique prépare ta commande")
        self.seller_action(order, "start_delivery", assigned_to="Moussa")
        self.assertContains(self.page(order), "en cours de livraison")

    def test_paid_order_hides_the_payment_text(self) -> None:
        order = self.order()
        self.seller_action(order, "confirm")
        self.seller_action(order, "start_delivery", assigned_to="Moussa")
        self.seller_action(order, "mark_delivered", cod_collected=True)
        resp = self.page(order)
        self.assertContains(resp, "Commande livrée et payée")
        self.assertNotContains(resp, "te contactera pour le paiement")
        self.assertNotContains(resp, WARNING)

    def test_delivered_but_unpaid_keeps_the_payment_block(self) -> None:
        order = self.order()
        self.seller_action(order, "confirm")
        self.seller_action(order, "start_delivery", assigned_to="Moussa")
        self.seller_action(order, "mark_delivered", cod_collected=False)
        resp = self.page(order)
        self.assertContains(resp, "Le paiement reste à régler")
        self.assertContains(resp, WARNING)
