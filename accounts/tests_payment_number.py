"""SPEC_06 F3.2 : numero qui recoit les paiements, et plage fictive des boutiques maison (F2.3)."""

from __future__ import annotations

from django.test import TestCase

from accounts.models import phone_validator
from accounts.services.house_shops import (
    HOUSE_PHONE_PREFIX,
    is_house_destination,
    is_reserved_house_phone,
)
from accounts.services.payment_number import payment_number_for
from core.countries import validate_international
from distrib.services.phones import build_e164
from distrib.tests_models import make_seller
from orders.testing_confirmation import make_distrib_product, make_sale, place_order


class PaymentNumberRuleTests(TestCase):
    def test_distributor_product_gives_the_distributor_number(self) -> None:
        _, seller, _, product = make_distrib_product(om="+22376000009")
        seller.payment_phone = "+22371112233"
        seller.save()
        found = payment_number_for(seller, [product.pk])
        self.assertEqual((found.phone, found.source), ("+22376000009", "distributor"))

    def test_distributor_without_number_never_falls_back_to_the_reseller(self) -> None:
        _, seller, _, product = make_distrib_product(om="")
        seller.payment_phone = "+22371112233"
        seller.save()
        found = payment_number_for(seller, [product.pk])
        self.assertEqual((found.phone, found.source), ("", "distributor"))

    def test_mixed_order_gives_no_number(self) -> None:
        _, seller, _, product = make_distrib_product()
        _, own = make_sale(seller, name="Produit propre")
        found = payment_number_for(seller, [product.pk, own.pk])
        self.assertEqual((found.phone, found.source), ("", ""))

    def test_independent_shop_uses_payment_phone_then_login_phone(self) -> None:
        seller = make_seller("+22370000001")
        self.assertEqual(payment_number_for(seller).phone, "+22370000001")
        self.assertEqual(payment_number_for(seller).source, "login")
        seller.payment_phone = "+22371112233"
        self.assertEqual(payment_number_for(seller).phone, "+22371112233")
        self.assertEqual(payment_number_for(seller).source, "payment_phone")

    def test_house_shop_never_shows_its_login_phone(self) -> None:
        seller = make_seller("+22301000001")
        seller.is_house_shop = True
        self.assertEqual(payment_number_for(seller).phone, "")
        seller.payment_phone = "+22371112233"
        self.assertEqual(payment_number_for(seller).phone, "+22371112233")


class ReservedRangeTests(TestCase):
    def test_reserved_numbers_pass_the_existing_validators(self) -> None:
        for number in (f"{HOUSE_PHONE_PREFIX}0000", f"{HOUSE_PHONE_PREFIX}9999"):
            phone_validator(number)
            self.assertEqual(validate_international(number), (number, ""))
            self.assertEqual(build_e164("223", number[4:]), (number, ""))
            self.assertTrue(is_reserved_house_phone(number))

    def test_other_spellings_and_other_numbers(self) -> None:
        self.assertTrue(is_reserved_house_phone("+223 01 00 00 01"))
        self.assertTrue(is_reserved_house_phone("0022301000001"))
        self.assertTrue(is_reserved_house_phone("22301000001"))
        for other in ("+22370000001", "+22301010000", "+223010000001", "", None):
            self.assertFalse(is_reserved_house_phone(other), other)

    def test_destination_covers_house_shop_numbers_outside_the_range(self) -> None:
        seller = make_seller("+22377000001")
        self.assertFalse(is_house_destination("+22377000001"))
        seller.is_house_shop = True
        seller.payment_phone = "+22377000002"
        seller.save()
        self.assertTrue(is_house_destination("+22377000001"))
        self.assertTrue(is_house_destination("77 00 00 02"))
        self.assertFalse(is_house_destination("+22370000009"))
