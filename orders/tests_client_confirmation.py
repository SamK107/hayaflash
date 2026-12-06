"""SPEC_06 F1.2 / D2 / D3 : champs poses a la creation de la commande."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from distrib.tests_models import make_seller
from orders.models import ClientConfirmationSettings, Order
from orders.services.client_confirmation import confirmation_delay
from orders.testing_confirmation import make_distrib_product, make_sale, place_order

ON = override_settings(CLIENT_CONFIRMATION_ENABLED=True)
OFF = override_settings(CLIENT_CONFIRMATION_ENABLED=False)


@ON
class NewOrderTests(TestCase):
    def setUp(self) -> None:
        self.seller = make_seller("+22370000001")
        self.sale, self.product = make_sale(self.seller)

    def test_token_state_and_deadline_are_set(self) -> None:
        before = timezone.now()
        order = place_order(self.sale, self.product)
        self.assertEqual(order.client_confirmation, "awaiting")
        self.assertGreaterEqual(len(order.client_confirmation_token), 40)
        self.assertNotIn("66554433", order.client_confirmation_token)
        delay = order.client_confirmation_deadline - before
        self.assertAlmostEqual(delay.total_seconds(), 7200, delta=60)

    def test_tokens_differ(self) -> None:
        a = place_order(self.sale, self.product)
        b = place_order(self.sale, self.product)
        self.assertNotEqual(a.client_confirmation_token, b.client_confirmation_token)

    def test_delay_is_read_from_the_admin_setting(self) -> None:
        ClientConfirmationSettings.objects.create(delay_minutes=60)
        self.assertEqual(confirmation_delay(), timedelta(minutes=60))
        order = place_order(self.sale, self.product)
        self.assertLess(order.client_confirmation_deadline, timezone.now() + timedelta(minutes=61))

    def test_default_delay_when_the_setting_cannot_be_read(self) -> None:
        with mock.patch.object(ClientConfirmationSettings.objects, "filter", side_effect=RuntimeError):
            self.assertEqual(confirmation_delay(), timedelta(minutes=120))

    def test_a_failure_never_blocks_the_order(self) -> None:
        with mock.patch(
            "orders.services.client_confirmation.confirmation_delay", side_effect=RuntimeError
        ), mock.patch(
            "orders.services.client_confirmation.payment_number_for", side_effect=RuntimeError
        ):
            order = place_order(self.sale, self.product)
        self.assertEqual(order.client_confirmation, "")
        self.assertIsNone(order.client_confirmation_token)
        self.assertEqual(order.payment_phone_snapshot, "")
        self.assertEqual(order.total_amount, 15000)

    def test_payment_number_is_frozen_on_the_order(self) -> None:
        self.seller.payment_phone = "+22371112233"
        self.seller.save()
        order = place_order(self.sale, self.product)
        self.seller.payment_phone = "+22374445566"
        self.seller.save()
        order.refresh_from_db()
        self.assertEqual(order.payment_phone_snapshot, "+22371112233")

    def test_distributor_number_is_frozen_for_distrib_products(self) -> None:
        _, _, sale, product = make_distrib_product(om="+22376000009")
        self.assertEqual(place_order(sale, product).payment_phone_snapshot, "+22376000009")

    def test_retry_keeps_the_same_token(self) -> None:
        from orders.services.create_order import create_order
        from orders.testing_confirmation import order_payload

        payload = order_payload(self.sale, self.product)
        first = create_order(payload)
        again = create_order(payload)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(
            Order.service_objects.get(pk=first.pk).client_confirmation_token,
            first.client_confirmation_token,
        )


@OFF
class FlagOffTests(TestCase):
    def test_no_confirmation_axis_when_the_flag_is_off(self) -> None:
        seller = make_seller("+22370000001")
        sale, product = make_sale(seller)
        order = place_order(sale, product)
        self.assertEqual(order.client_confirmation, "")
        self.assertIsNone(order.client_confirmation_token)
        self.assertIsNone(order.client_confirmation_deadline)
