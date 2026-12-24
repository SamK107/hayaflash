from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import SellerProfile
from delivery.models import Delivery
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order, OrderStatus
from accounts.testing_helpers import NoSellerProfileMixin
from django.urls import reverse

User = get_user_model()


def _valid_delivery(**overrides) -> dict:
    base = {
        "address_text": "Hamdallaye ACI, Rue 312, Bamako",
        "geo_method": "manual",
    }
    base.update(overrides)
    return base


class DeliveryTestFixture(TestCase):
    def setUp(self) -> None:
        self.seller_user = User.objects.create_user(
            phone="+15550007777",
            password="x",
            display_name="Seller",
        )
        self.seller = SellerProfile.objects.create(user=self.seller_user)
        self.other_user = User.objects.create_user(
            phone="+15550008888",
            password="x",
            display_name="Other",
        )
        SellerProfile.objects.create(user=self.other_user)
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            title="Drop",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
            status=FlashSaleStatus.LIVE,
            owner=self.seller,
        )
        from products.models import FlashSaleProduct, Product

        self.product = Product.objects.create(
            owner=self.seller,
            name="Widget",
            stock_available=10,
            stock_initial=10,
            price=Decimal("1999"),
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product)
        self.api = APIClient()

    def _order_body(self, **overrides) -> dict:
        base = {
            "flash_sale_id": self.sale.pk,
            "product_id": self.product.pk,
            "name": "Client X",
            "phone": "+15559990002",
            "quantity": 2,
            "client_request_id": str(uuid4()),
            "delivery": _valid_delivery(),
        }
        base.update(overrides)
        return base


class CreateOrderDeliveryIntegrationTests(DeliveryTestFixture):
    def test_create_order_creates_delivery_with_cod_amount(self) -> None:
        resp = self.api.post("/api/v1/orders/", self._order_body(), format="json")
        self.assertEqual(resp.status_code, 201, resp.content)
        order_id = resp.data["id"]
        order = Order.service_objects.get(pk=order_id)
        self.assertEqual(order.total_amount, Decimal("3998"))
        delivery = Delivery.objects.get(order_id=order_id)
        self.assertEqual(delivery.cod_amount, Decimal("3998"))
        self.assertEqual(delivery.address_text, _valid_delivery()["address_text"])
        self.assertIn("delivery_id", resp.data["delivery"])

    def test_create_order_requires_address_min_10_chars(self) -> None:
        body = self._order_body(
            delivery={"address_text": "short", "geo_method": "manual"},
        )
        resp = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_create_order_accepts_voice_note_without_written_address(self) -> None:
        """Illiterate customers can rely on the voice note alone."""
        body = self._order_body(
            delivery={
                "address_text": "",
                "geo_method": "manual",
                "audio_base64": "QUJDRA==",
            },
        )
        resp = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(resp.status_code, 201, resp.content)

    def test_create_order_rejects_missing_address_and_voice_note(self) -> None:
        body = self._order_body(
            delivery={"address_text": "", "geo_method": "manual"},
        )
        resp = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_create_order_validates_coordinates(self) -> None:
        body = self._order_body(
            delivery={
                "address_text": "Valid address text here",
                "latitude": 999,
                "longitude": 0,
                "geo_method": "gps",
            },
        )
        resp = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_create_order_idempotent_returns_same_delivery(self) -> None:
        rid = str(uuid4())
        body = self._order_body(client_request_id=rid)
        r1 = self.api.post("/api/v1/orders/", body, format="json")
        r2 = self.api.post("/api/v1/orders/", body, format="json")
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.data.get("already_exists"))
        self.assertEqual(Delivery.objects.filter(order_id=r1.data["id"]).count(), 1)


class DeliveryAdvanceAPITests(DeliveryTestFixture):
    def setUp(self) -> None:
        super().setUp()
        resp = self.api.post("/api/v1/orders/", self._order_body(), format="json")
        self.assertEqual(resp.status_code, 201)
        self.order = Order.service_objects.get(pk=resp.data["id"])
        self.delivery = Delivery.objects.get(order_id=self.order.pk)

    def test_advance_delivery_start_requires_auth(self) -> None:
        resp = self.api.patch(
            f"/api/v1/delivery/{self.delivery.pk}/advance/",
            {"action": "confirm"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_seller_cannot_access_other_seller_delivery(self) -> None:
        self.api.force_authenticate(user=self.other_user)
        resp = self.api.patch(
            f"/api/v1/delivery/{self.delivery.pk}/advance/",
            {"action": "confirm"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_advance_delivery_mark_delivered_sets_cod(self) -> None:
        self.api.force_authenticate(user=self.seller_user)
        r1 = self.api.patch(
            f"/api/v1/delivery/{self.delivery.pk}/advance/",
            {"action": "confirm"},
            format="json",
        )
        self.assertEqual(r1.status_code, 200)
        r2 = self.api.patch(
            f"/api/v1/delivery/{self.delivery.pk}/advance/",
            {"action": "start_delivery", "assigned_to": "Moussa D."},
            format="json",
        )
        self.assertEqual(r2.status_code, 200)
        r3 = self.api.patch(
            f"/api/v1/delivery/{self.delivery.pk}/advance/",
            {"action": "mark_delivered", "cod_collected": True},
            format="json",
        )
        self.assertEqual(r3.status_code, 200)
        self.delivery.refresh_from_db()
        self.order.refresh_from_db()
        self.assertTrue(self.delivery.cod_collected)
        self.assertEqual(self.order.status, OrderStatus.DELIVERED)
        self.assertEqual(self.delivery.status, Delivery.Status.DELIVERED)

    def test_list_deliveries_for_seller(self) -> None:
        self.api.force_authenticate(user=self.seller_user)
        resp = self.api.get(
            f"/api/v1/delivery/?flash_sale_id={self.sale.pk}",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["count"], 1)
        self.assertIn("summary", resp.data)


class SellerDeliveryActionFormCsrfTests(DeliveryTestFixture):
    """
    Garde-fou : le formulaire HTML classique "En livraison" (pas HTMX)
    echouait systematiquement avec 403 "CSRF token missing". Cause reelle :
    delivery_list.html incluait delivery_row.html avec `only`, ce qui prive
    le sous-template du context processor csrf -> {% csrf_token %} rend une
    chaine vide, SANS AUCUN <input>. Les boutons HTMX voisins fonctionnaient
    quand meme car base.html pousse un header X-CSRFToken global (lu depuis
    le cookie en JS, independant du HTML rendu) — seul ce formulaire nu en
    dependait vraiment. Django.test.Client desactive la verification CSRF
    par defaut : `enforce_csrf_checks=True` est necessaire pour detecter ca.
    """

    def setUp(self) -> None:
        super().setUp()
        # _rate_limited_partial_html met en cache par uid ; SQLite reutilise
        # les memes PK apres rollback entre tests, donc sans ce clear() un
        # cache-hit d'un test precedent peut faire echouer celui-ci (get_token()
        # jamais appele -> pas de Set-Cookie csrftoken pour CE client de test).
        from django.core.cache import cache

        cache.clear()

        resp = self.api.post("/api/v1/orders/", self._order_body(), format="json")
        self.assertEqual(resp.status_code, 201)
        self.order = Order.service_objects.get(pk=resp.data["id"])
        self.delivery = Delivery.objects.get(order_id=self.order.pk)
        # Amene la commande a l'etat ou can_start_delivery est True.
        self.order.status = OrderStatus.CONFIRMED
        self.order.save(update_fields=["status"])

        self.client = self.client_class(enforce_csrf_checks=True)
        self.client.force_login(self.seller_user)

    def test_start_delivery_form_has_csrf_input_rendered(self) -> None:
        resp = self.client.get(
            f"/orders/seller/deliveries/partials/list/?flash_sale_id={self.sale.pk}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"csrfmiddlewaretoken", resp.content)

    def test_start_delivery_plain_form_post_succeeds(self) -> None:
        list_resp = self.client.get(
            f"/orders/seller/deliveries/partials/list/?flash_sale_id={self.sale.pk}"
        )
        import re

        match = re.search(
            rb'name="csrfmiddlewaretoken" value="([^"]+)"', list_resp.content
        )
        self.assertIsNotNone(match, "Le formulaire doit contenir un token CSRF")
        token = match.group(1).decode()

        resp = self.client.post(
            f"/orders/seller/deliveries/{self.delivery.pk}/action/",
            {
                "action": "start_delivery",
                "assigned_to": "Moussa D.",
                "csrfmiddlewaretoken": token,
            },
        )
        # Envoi classique (sans HTMX) : redirection vers la page complete, jamais
        # un fragment nu (F-72) ; l'action est bien enregistree.
        self.assertEqual(resp.status_code, 302, resp.content)
        self.assertIn(f"flash_sale_id={self.sale.pk}", resp["Location"])
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, Delivery.Status.IN_TRANSIT)
        self.assertEqual(self.delivery.assigned_to, "Moussa D.")

    def test_start_delivery_form_includes_courier_name_input(self) -> None:
        """
        Bug lie mais distinct, decouvert en corrigeant le CSRF : le formulaire
        ne contenait aucun champ `assigned_to` alors que le service l'exige
        (ValidationError "Courier name is required.") — le bouton "En
        livraison" echouait donc de toute facon, meme une fois le CSRF admis.
        """
        resp = self.client.get(
            f"/orders/seller/deliveries/partials/list/?flash_sale_id={self.sale.pk}"
        )
        self.assertIn(b'name="assigned_to"', resp.content)


class NoSellerProfileDeliveryTests(NoSellerProfileMixin, TestCase):
    def test_dashboard_redirects_fragments_403(self):
        self.assert_no_profile_redirects(reverse("orders:seller_deliveries_dashboard"))
        self.assert_forbidden_not_500(reverse("orders:seller_deliveries_summary"))
        self.assert_forbidden_not_500(reverse("orders:seller_deliveries_list"))


class ApproximatePositionTests(DeliveryTestFixture):
    """Une position GPS imprecise est signalee a la boutique (F-234)."""

    def setUp(self) -> None:
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        resp = self.api.post("/api/v1/orders/", self._order_body(), format="json")
        self.assertEqual(resp.status_code, 201)
        self.client.force_login(self.seller_user)

    def _page(self, accuracy, coords=(12.59, -7.92)) -> str:
        Delivery.objects.update(latitude=coords[0], longitude=coords[1], geo_accuracy=accuracy)
        page = self.client.get(
            f"/orders/seller/deliveries/partials/list/?flash_sale_id={self.sale.pk}"
        ).content.decode()
        self.assertIn("Client X", page)
        return page

    def test_kilometre_accuracy_is_announced(self) -> None:
        self.assertIn("Position approximative (à environ 2 km près)", self._page(2000))

    def test_metre_accuracy_is_announced(self) -> None:
        self.assertIn("à environ 350 m près", self._page(347))

    def test_precise_or_unknown_position_has_no_warning(self) -> None:
        for accuracy in (25, 100, None):
            with self.subTest(accuracy=accuracy):
                self.assertNotIn("Position approximative", self._page(accuracy))
