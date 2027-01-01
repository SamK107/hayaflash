"""Boutiques maison : « Livré par un partenaire », la mention de vente, et le grossiste jamais montre."""

from __future__ import annotations

import html as html_mod
import re
from datetime import timedelta
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from distrib.models import Distributor, WholesaleProduct
from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order
from orders.services.client_confirmation import send_request_url
from orders.testing_confirmation import (
    CLIENT_PHONE,
    make_distrib_product,
    make_sale,
    place_order,
)

MARK = 'data-testid="partner-label"'
LABEL = "Livré par un partenaire"
NOTICE = "Vendu par HayaFlash, livré et encaissé par notre partenaire."
# F-258 : l'avertissement d'une boutique maison ne parle ni de « vendeuse » ni de paiement avant.
HOUSE_WARNING = (
    "Paie à notre partenaire à la livraison, une fois le produit vérifié et conforme. "
    "Ne paie rien avant d'avoir vu l'article."
)
SELLER_WARNING = "ne garantit pas les transactions entre toi et la vendeuse"
CONTACT = "Un problème ? Écris-nous sur WhatsApp."
TEAM = "+223 70 99 88 77"  # numero fictif de test
TEAM_LINK = "https://wa.me/22370998877"


@override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False)
class HouseShopPartnerTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.seller.business_name = "Haya Sélection Mode"
        self.seller.save(update_fields=["business_name"])
        self.sale, self.product = make_sale(self.seller)

    def _house(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        cache.clear()

    def _get(self, url: str, **headers):
        return self.client.get(url, **headers)

    def _html(self, url: str) -> str:
        return self._get(url).content.decode()

    def _sale_url(self) -> str:
        return f"/f/{self.sale.public_slug}/"

    def _shop_url(self) -> str:
        return reverse("public_seller", args=[self.seller.public_slug])

    def _market_url(self) -> str:
        return reverse("flash_sale_calendar")

    def _move(self, *, start: timedelta, end: timedelta, status) -> None:
        now = timezone.now()
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=now + start, end_time=now + end, status=status
        )
        cache.clear()

    def _assert_label(self, url: str) -> None:
        html = self._html(url)
        self.assertIn(MARK, html)
        self.assertIn(LABEL, html)
        self.assertIn("Haya Sélection Mode", html)  # le nom reste

    # ── Page de vente ─────────────────────────────────────────────────────

    def test_sale_page(self) -> None:
        self._house()
        self._assert_label(self._sale_url())

    def test_ended_sale_page(self) -> None:
        self._house()
        self._move(start=timedelta(hours=-3), end=timedelta(minutes=-10), status=FlashSaleStatus.COMPLETED)
        self._assert_label(self._sale_url())

    # ── Page boutique ─────────────────────────────────────────────────────

    def test_shop_page(self) -> None:
        self._house()
        self._assert_label(self._shop_url())

    # ── Marche : en direct, prochaine vente, terminee ─────────────────────

    def test_market_live_card(self) -> None:
        self._house()
        self._assert_label(self._market_url())

    def test_market_next_sale(self) -> None:
        self._house()
        self._move(start=timedelta(minutes=30), end=timedelta(hours=2), status=FlashSaleStatus.SCHEDULED)
        self._assert_label(self._market_url())

    def test_market_upcoming_row(self) -> None:
        """La deuxieme vente a venir est une ligne, pas la vedette."""
        other = make_seller("+22370000002", "Awa")
        other_sale, _ = make_sale(other, name="Autre sac")
        now = timezone.now()
        FlashSale.objects.filter(pk=other_sale.pk).update(
            start_time=now + timedelta(minutes=20), end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.SCHEDULED,
        )
        self._house()
        self._move(start=timedelta(minutes=40), end=timedelta(hours=2), status=FlashSaleStatus.SCHEDULED)
        self.assertEqual(self._html(self._market_url()).count(MARK), 1)

    def test_market_ended_card(self) -> None:
        self._house()
        self._move(start=timedelta(hours=-3), end=timedelta(minutes=-10), status=FlashSaleStatus.COMPLETED)
        self._assert_label(self._market_url())

    def test_market_does_not_query_once_per_sale(self) -> None:
        def count() -> int:
            cache.clear()
            with CaptureQueriesContext(connection) as ctx:
                self._get(self._market_url())
            return sum("accounts_sellerprofile" in q["sql"] for q in ctx.captured_queries)

        one = count()
        for index in range(3):
            make_sale(make_seller(f"+2237000010{index}", f"V{index}"), name=f"Sac {index}")
        self.assertEqual(count(), one)

    # ── Confirmation ──────────────────────────────────────────────────────

    def test_confirmation_page(self) -> None:
        self._house()
        order = place_order(self.sale, self.product)
        self._assert_label(f"/c/{order.client_confirmation_token}/")

    # ── Autres boutiques, cache ───────────────────────────────────────────

    def test_no_badge_for_other_shops(self) -> None:
        order = place_order(self.sale, self.product)
        for url in (self._sale_url(), self._shop_url(), self._market_url(),
                    f"/c/{order.client_confirmation_token}/"):
            self.assertNotIn(MARK, self._html(url), url)

    def test_marking_the_shop_changes_the_shop_page_etag(self) -> None:
        before = self._get(self._shop_url())["ETag"]
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        after = self._get(self._shop_url(), HTTP_IF_NONE_MATCH=before)
        self.assertEqual(after.status_code, 200)
        self.assertNotEqual(after["ETag"], before)

    # ── Mention de vente et contact ──────────────────────────────────────

    def _notice_urls(self) -> dict[str, str]:
        order = place_order(self.sale, self.product)
        return {"vente": self._sale_url(), "confirmation": f"/c/{order.client_confirmation_token}/"}

    def _assert_notice(self, html: str, where: str) -> None:
        self.assertEqual(html.count(NOTICE), 1, where)
        self.assertIn(CONTACT, html, where)
        self.assertIn(f'href="{TEAM_LINK}"', html, where)

    @override_settings(HAYAFLASH_TEAM_WHATSAPP=TEAM)
    def test_notice_on_sale_and_confirmation_pages(self) -> None:
        self._house()
        for where, url in self._notice_urls().items():
            self._assert_notice(self._html(url), where)

    @override_settings(HAYAFLASH_TEAM_WHATSAPP=TEAM)
    def test_notice_on_waiting_and_ended_sale_pages(self) -> None:
        self._house()
        self._move(start=timedelta(minutes=30), end=timedelta(hours=2), status=FlashSaleStatus.SCHEDULED)
        self._assert_notice(self._html(self._sale_url()), "attente")
        self._move(start=timedelta(hours=-3), end=timedelta(minutes=-10), status=FlashSaleStatus.COMPLETED)
        self._assert_notice(self._html(self._sale_url()), "terminee")

    def test_number_written_without_country_code_is_read_as_malian(self) -> None:
        """Sans 223, « 70998877 » donnerait un lien vers un autre pays."""
        self._house()
        for value in ("70 99 88 77", "22370998877", "+223 70 99 88 77", "0022370998877"):
            with override_settings(HAYAFLASH_TEAM_WHATSAPP=value):
                cache.clear()
                self.assertIn(f'href="{TEAM_LINK}"', self._html(self._sale_url()), value)

    def test_without_number_no_contact_sentence(self) -> None:
        self._house()
        urls = self._notice_urls()
        for value in ("", "a completer"):
            with override_settings(HAYAFLASH_TEAM_WHATSAPP=value):
                cache.clear()
                for where, url in urls.items():
                    html = self._html(url)
                    self.assertIn(NOTICE, html, where)
                    self.assertNotIn("Écris-nous", html, where)
                    self.assertNotIn('href="https://wa.me/"', html, where)

    @override_settings(HAYAFLASH_TEAM_WHATSAPP=TEAM)
    def test_no_notice_for_other_shops(self) -> None:
        for where, url in self._notice_urls().items():
            html = self._html(url)
            self.assertNotIn(NOTICE, html, where)
            self.assertNotIn(TEAM_LINK, html, where)

    def test_setting_the_number_changes_the_sale_page_etag(self) -> None:
        self._house()
        before = self._get(self._sale_url())["ETag"]
        with override_settings(HAYAFLASH_TEAM_WHATSAPP=TEAM):
            after = self._get(self._sale_url(), HTTP_IF_NONE_MATCH=before)
        self.assertEqual(after.status_code, 200)


@override_settings(
    CLIENT_CONFIRMATION_ENABLED=True,
    CLIENT_CONFIRMATION_AUTO_CANCEL=False,
    DISTRIB_ENABLED=True,
    HAYAFLASH_TEAM_WHATSAPP=TEAM,
)
class WholesalerStaysHiddenTests(TestCase):
    """Ni le nom, ni les numeros, ni le prix de gros du grossiste sur les surfaces clientes."""

    NAME = "Grossiste Secret SARL"
    CONTACT_PHONE = "+22377123456"
    OM = "+22376000009"

    def setUp(self) -> None:
        cache.clear()
        distributor, self.seller, self.sale, self.product = make_distrib_product(om=self.OM)
        Distributor.objects.filter(pk=distributor.pk).update(
            business_name=self.NAME, contact_phone=self.CONTACT_PHONE
        )
        distributor.user.display_name = self.NAME
        distributor.user.save(update_fields=["display_name"])
        WholesaleProduct.objects.filter(distributor=distributor).update(wholesale_price=31279)

    def _house(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        cache.clear()

    def _leaks(self, text: str) -> list[str]:
        compact = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d)", "", text)
        found = [w for w in (self.NAME, "Grossiste Secret") if w in text]
        found += [n for n in ("77123456", "76000009") if n in compact]
        if re.search(r"(?<![0-9a-zA-Z_-])31279(?![0-9a-zA-Z_-])", compact):
            found.append("31279")
        return found

    def test_detector_sees_the_wholesaler_number_on_an_ordinary_shop(self) -> None:
        html = self.client.get(f"/f/{self.sale.public_slug}/").content.decode()
        self.assertIn("76000009", self._leaks(html))

    def test_nothing_leaks_to_the_client(self) -> None:
        self._house()
        with self.captureOnCommitCallbacks(execute=True):  # cree la ligne de suivi du grossiste
            created = self.client.post(
                "/api/v1/orders/",
                {
                    "flash_sale_id": self.sale.pk, "product_id": self.product.pk, "quantity": 1,
                    "name": "Fatoumata Diallo", "phone": CLIENT_PHONE, "client_request_id": str(uuid4()),
                    "address_text": "Hamdallaye ACI, porte 18",
                },
                content_type="application/json",
            )
        self.assertEqual(created.status_code, 201, created.content)
        order_id = Order.service_objects.latest("pk").pk
        order = Order.service_objects.get(pk=order_id)
        slug = self.sale.public_slug
        surfaces = {"reponse de commande": created.content.decode()}
        for url in (
            f"/f/{slug}/",
            f"/order/?flash_sale_id={self.sale.pk}&product_id={self.product.pk}",
            f"/c/{order.client_confirmation_token}/",
            reverse("public_seller", args=[self.seller.public_slug]),
            reverse("flash_sale_calendar"),
            f"/api/v1/flash-sales/{slug}/",
            "/api/v1/flash-sales/",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            surfaces[url] = response.content.decode()
        receipt = self.client.post("/distrib/recu/", {"order_id": order_id, "phone": CLIENT_PHONE})
        self.assertTrue(receipt.json()["lines"], "le code de reception doit etre rendu")
        surfaces["code de reception"] = receipt.content.decode()
        surfaces["message WhatsApp"] = send_request_url(order, lambda path: f"https://hf.test{path}")
        for where, text in surfaces.items():
            self.assertEqual(self._leaks(text), [], where)


@override_settings(CLIENT_CONFIRMATION_ENABLED=True, CLIENT_CONFIRMATION_AUTO_CANCEL=False,
                   HAYAFLASH_TEAM_WHATSAPP=TEAM)
class HouseShopPaymentWarningTests(TestCase):
    """F-258 : sur une boutique maison, le partenaire livre et encaisse, partout le meme discours."""

    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.sale, self.product = make_sale(self.seller)

    def _house(self) -> None:
        self.seller.is_house_shop = True
        self.seller.save(update_fields=["is_house_shop"])
        cache.clear()

    def _pages(self) -> dict[str, str]:
        order = place_order(self.sale, self.product)
        urls = {
            "vente": f"/f/{self.sale.public_slug}/",
            "commande": reverse("client_order")
            + f"?flash_sale_id={self.sale.pk}&product_id={self.product.pk}",
            "confirmation": f"/c/{order.client_confirmation_token}/",
        }
        cache.clear()
        return {name: html_mod.unescape(self.client.get(url).content.decode()) for name, url in urls.items()}

    def test_house_shop_pages_name_the_partner_as_the_one_paid(self) -> None:
        self._house()
        for name, html in self._pages().items():
            with self.subTest(page=name):
                self.assertIn(HOUSE_WARNING, html)
                self.assertIn(NOTICE, html)
                self.assertNotIn(SELLER_WARNING, html)
                self.assertNotIn("Si tu choisis de payer avant", html)

    def test_other_shops_keep_the_current_warning(self) -> None:
        for name, html in self._pages().items():
            with self.subTest(page=name):
                self.assertIn(SELLER_WARNING, html)
                self.assertNotIn(HOUSE_WARNING, html)
                self.assertNotIn(NOTICE, html)

