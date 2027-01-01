"""Fil de vente (GET /f/<slug>/feed/) : messages 100 % reels, sans donnee personnelle."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.services.suspension import suspend_shop
from analytics.tests import ViralGrowthFixture
from flash_sales.models import FlashSale, FlashSaleStatus, SaleInterest
from orders.models import Order, OrderStatus
from orders.services.create_order import create_order
from products.models import FlashSaleProduct, Product, ProductMedia, ProductVariant

# Huit chiffres ou plus, meme separes : ce qui ressemble a un numero.
PHONE_RE = re.compile(r"(?:\d[\s.\-_/()]*){8,}")


class SaleFeedFixture(ViralGrowthFixture):
    def _url(self, sale=None):
        return reverse("flash_sale_feed", kwargs={"slug": (sale or self.sale).public_slug})

    def _get(self):
        cache.clear()
        return self.client.get(self._url())

    def _feed(self):
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def _texts(self, kind=None):
        return [m["text"] for m in self._feed()["messages"] if kind in (None, m["kind"])]

    def _stock(self, value, product=None):
        product = product or self.product
        Product.objects.filter(pk=product.pk).update(stock_available=value)

    def _promo(self, price):
        FlashSaleProduct.objects.filter(flash_sale=self.sale, product=self.product).update(
            promo_price=price
        )

    def _color(self, value, stock, type_="couleur"):
        ProductVariant.objects.create(
            product=self.product, type=type_, value=value, stock=stock
        )


class SaleFeedContentTests(SaleFeedFixture):
    def test_live_feed_shape(self) -> None:
        resp = self._get()
        self.assertEqual(resp["Cache-Control"], "no-store")
        self.assertEqual(len(resp.cookies), 0)
        data = resp.json()
        self.assertEqual(data["state"], "live")
        self.assertEqual(data["shop_name"], "Awa Boutique")
        self.assertEqual(data["shop_key"], self.seller.public_slug)
        self.assertRegex(data["time_template"], r"^Il te reste (2 h|1 h 59) pour commander$")
        self.assertAlmostEqual(data["seconds_left"], 7200, delta=5)
        self.assertIn({"code": "223", "length": 8}, data["countries"])
        self.assertEqual(
            data["messages"],
            [
                {
                    "id": f"product-{self.product.pk}",
                    "kind": "product",
                    "text": "Disponible : Sac wax",
                    "title": "Disponible",
                    "detail": "Sac wax",
                    "image": "",
                }
            ],
        )
        self.assertRegex(data["time_title"], r"^(2 h|1 h 59) restantes$")
        self.assertEqual(data["time_detail"], "pour commander")

    def test_time_left_is_written_in_hours_then_minutes(self) -> None:
        for seconds, title in ((6030, "1 h 40 restantes"), (3930, "1 h 05 restantes"), (2130, "Plus que 35 min")):
            FlashSale.objects.filter(pk=self.sale.pk).update(
                end_time=timezone.now() + timedelta(seconds=seconds)
            )
            self.assertEqual(self._feed()["time_title"], title)

    def test_pill_title_and_detail_per_kind(self) -> None:
        self._promo(Decimal("12000"))
        for _ in range(3):
            create_order(self._payload())
        self._stock(2)
        pills = {m["kind"]: (m["title"], m["detail"]) for m in self._feed()["messages"]}
        self.assertEqual(pills["stock"], ("Plus que 2", "Sac wax"))
        self.assertEqual(pills["promo"], ("12 000 FCFA · −20 %", "Sac wax"))
        self.assertEqual(pills["orders"], ("3 commandes", "sur cette vente"))

    def test_pill_shows_the_product_photo(self) -> None:
        ProductMedia.objects.create(product=self.product, file="products/images/sac.jpg")
        message = self._feed()["messages"][0]
        self.assertTrue(message["image"].endswith("products/images/sac.jpg"), message["image"])

    def test_low_stock_only_at_three_or_less(self) -> None:
        self._stock(4)
        self.assertEqual(self._texts("stock"), [])
        self._stock(3)
        self.assertEqual(self._texts("stock"), ["Plus que 3 en stock : Sac wax"])
        self._stock(1)
        self.assertEqual(self._texts("stock"), ["Plus que 1 en stock : Sac wax"])

    def test_sold_out_product_is_never_announced_and_time_message_disappears(self) -> None:
        self._stock(0)
        self._promo(Decimal("12000"))
        self._color("Rouge", 3)
        data = self._feed()
        self.assertEqual(data["messages"], [])
        self.assertEqual(data["time_template"], "")

    def test_inactive_product_is_not_announced(self) -> None:
        FlashSaleProduct.objects.filter(flash_sale=self.sale).update(is_active=False)
        self.assertEqual(self._texts(), [])

    def test_only_colors_really_in_stock(self) -> None:
        self._color("Rouge", 2)
        self._color("Vert", 0)
        self._color("Bleu", 1, type_="Coloris")
        self._color("XL", 5, type_="taille")
        self.assertEqual(self._texts("product"), ["Sac wax disponible en Rouge, Bleu"])

    def test_long_color_list_is_bounded(self) -> None:
        for value in ("Rouge", "Vert", "Bleu", "Noir", "Blanc", "Rose"):
            self._color(value, 1)
        self.assertEqual(
            self._texts("product"), ["Sac wax disponible en Rouge, Vert, Bleu, Noir et plus"]
        )

    def test_promo_price_in_whole_fcfa(self) -> None:
        self._promo(Decimal("12000"))
        self.assertEqual(
            self._texts("promo"), ["Prix promo : Sac wax à 12 000 FCFA au lieu de 15 000 FCFA"]
        )

    @override_settings(HAYAFLASH_PROMO_DISPLAY=False)
    def test_promo_switch_off_hides_promo(self) -> None:
        self._promo(Decimal("12000"))
        self.assertEqual(self._texts("promo"), [])

    def test_order_total_only_from_three_and_without_cancelled(self) -> None:
        orders = [create_order(self._payload()) for _ in range(2)]
        self.assertEqual(self._texts("orders"), [])
        orders.append(create_order(self._payload()))
        self.assertEqual(self._texts("orders"), ["3 commandes déjà passées sur cette vente"])
        Order.service_objects.filter(pk=orders[0].pk).update(status=OrderStatus.CANCELLED)
        self.assertEqual(self._texts("orders"), [])

    def test_messages_alternate_between_kinds(self) -> None:
        self._stock(2)
        self._promo(Decimal("12000"))
        kinds = [m["kind"] for m in self._feed()["messages"]]
        self.assertEqual(kinds, ["stock", "promo", "product"])


class SaleFeedPrivacyTests(SaleFeedFixture):
    def test_no_buyer_identity_nor_any_phone(self) -> None:
        for _ in range(3):
            create_order(self._payload(customer_name="Mariam Secrete"))
        SaleInterest.objects.create(flash_sale=self.sale, phone="+22370009999", name="Fanta")
        body = json.dumps(self._feed()["messages"], ensure_ascii=False)
        for secret in ("Mariam", "Secrete", "Fanta", "70009999", "5559991234", "15550001111", "Hamdallaye"):
            self.assertNotIn(secret, body)

    def test_phone_numbers_typed_in_seller_texts_are_removed(self) -> None:
        Product.objects.filter(pk=self.product.pk).update(name="Sac wax tel +223 76 12 34 56")
        self._color("Rouge 76.12.34.56", 2)
        self.seller.business_name = "Awa 0022376123456 Boutique"
        self.seller.save()
        self._stock(2)
        data = self._feed()
        self.assertEqual(data["shop_name"], "Awa Boutique")
        texts = [m["text"] for m in data["messages"]]
        self.assertIn("Plus que 2 en stock : Sac wax tel", texts)
        self.assertIn("Sac wax tel disponible en Rouge", texts)
        for text in texts + [data["shop_name"]]:
            self.assertIsNone(PHONE_RE.search(text), text)

    def test_strip_phone_numbers_keeps_prices_and_sizes(self) -> None:
        from analytics.services.sale_feed import strip_phone_numbers

        self.assertEqual(strip_phone_numbers("Lot 2 x 15 000 taille 38"), "Lot 2 x 15 000 taille 38")
        self.assertEqual(strip_phone_numbers("Appelle (76) 12-34-56 vite"), "Appelle vite")
        self.assertEqual(strip_phone_numbers("76123456"), "")

    def test_name_that_is_only_a_number_is_replaced(self) -> None:
        Product.objects.filter(pk=self.product.pk).update(name="76 12 34 56")
        self.seller.business_name = "76123456"
        self.seller.save()
        data = self._feed()
        self.assertEqual(data["shop_name"], "cette boutique")
        self.assertEqual([m["text"] for m in data["messages"]], ["Disponible : un article"])


class SaleFeedStateTests(SaleFeedFixture):
    def _window(self, start, end, status=FlashSaleStatus.LIVE):
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=timezone.now() + start, end_time=timezone.now() + end, status=status
        )

    def _assert_closed(self) -> None:
        data = self._feed()
        self.assertEqual(data["state"], "closed")
        self.assertEqual(data["messages"], [])
        self.assertEqual(data["seconds_left"], 0)

    def test_ended_sale_still_marked_live_is_closed(self) -> None:
        self._window(timedelta(hours=-3), timedelta(minutes=-1))
        self._assert_closed()

    def test_future_sale_is_closed(self) -> None:
        self._window(timedelta(hours=1), timedelta(hours=2), FlashSaleStatus.SCHEDULED)
        self._assert_closed()

    def test_sale_closed_by_seller_is_closed(self) -> None:
        self._window(timedelta(hours=-1), timedelta(hours=1), FlashSaleStatus.CLOSED)
        self._assert_closed()

    def test_scheduled_sale_inside_its_window_is_live(self) -> None:
        self._window(timedelta(hours=-1), timedelta(hours=1), FlashSaleStatus.SCHEDULED)
        self.assertEqual(self._feed()["state"], "live")

    def test_suspended_shop_is_404_even_with_a_cached_feed(self) -> None:
        self.assertEqual(self._get().status_code, 200)
        suspend_shop(self.seller, actor=None, reason="Test fil")
        self.assertEqual(self.client.get(self._url()).status_code, 404)

    def test_unknown_slug_404_and_read_only(self) -> None:
        self.assertEqual(self.client.get("/f/nexiste-pas/feed/").status_code, 404)
        self.assertEqual(self.client.post(self._url()).status_code, 405)

    def test_messages_cached_but_time_left_always_fresh(self) -> None:
        from analytics.services.sale_feed import FEED_CACHE_SECONDS

        self.assertTrue(10 <= FEED_CACHE_SECONDS <= 15)
        self.assertEqual(self._get().json()["messages"][0]["text"], "Disponible : Sac wax")
        Product.objects.filter(pk=self.product.pk).update(name="Autre nom")
        FlashSale.objects.filter(pk=self.sale.pk).update(
            end_time=timezone.now() + timedelta(minutes=10)
        )
        with self.assertNumQueries(1):
            data = self.client.get(self._url()).json()
        self.assertEqual(data["messages"][0]["text"], "Disponible : Sac wax")
        self.assertAlmostEqual(data["seconds_left"], 600, delta=5)


class SaleFeedPageTests(SaleFeedFixture):
    def _page(self, name="public_flash_sale", slug=None):
        cache.clear()
        resp = self.client.get(reverse(name, kwargs={"slug": slug or self.sale.public_slug}))
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def _shop_page(self):
        return self._page("public_seller", self.seller.public_slug)

    def _assert_feed(self, html):
        self.assertEqual(html.count(f'data-feed-url="{self._url()}"'), 1)
        self.assertEqual(html.count("js/hf-sale-feed.js"), 1)
        self.assertEqual(html.count("css/hf-sale-feed.css"), 1)
        # Charge une seule fois : un double chargement doublerait le pouls.
        self.assertEqual(html.count("js/hf-live-pulse.js"), 1)
        self.assertLess(html.index("js/hf-live-pulse.js"), html.index("js/hf-sale-feed.js"))

    def _assert_no_feed(self, html):
        self.assertNotIn("data-feed-url", html)
        self.assertNotIn("hf-sale-feed", html)

    def test_live_sale_page_has_the_feed(self) -> None:
        self._assert_feed(self._page())

    def test_shop_page_has_the_feed_of_its_live_sale(self) -> None:
        self._assert_feed(self._shop_page())

    def test_no_feed_before_opening_nor_after_the_end(self) -> None:
        now = timezone.now()
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=now + timedelta(hours=1),
            end_time=now + timedelta(hours=2),
            status=FlashSaleStatus.SCHEDULED,
        )
        self._assert_no_feed(self._page())
        self._assert_no_feed(self._shop_page())
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=now - timedelta(hours=3),
            end_time=now - timedelta(hours=2),
            status=FlashSaleStatus.LIVE,
        )
        self._assert_no_feed(self._page())
        self._assert_no_feed(self._shop_page())


class SaleEventTests(SaleFeedFixture):
    """Evenements reels de la vente : les commandes recentes, sans rien sur l'acheteuse."""

    def _order(self, key="evt-1"):
        return create_order({
            "flash_sale_id": self.sale.pk,
            "customer_name": "Fatoumata Diallo",
            "customer_phone": "+22370000123",
            "client_request_id": key,
            "items": [{"product_id": self.product.pk, "quantity": 1}],
            "delivery": {"address_text": "Quartier fictif, rue 1, Bamako", "geo_method": "manual"},
        })

    def test_no_order_no_event(self) -> None:
        self.assertEqual(self._feed()["events"], [])

    def test_recent_order_is_an_event_without_buyer_data(self) -> None:
        order = self._order()
        events = self._feed()["events"]
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["kind"], "order")
        self.assertEqual(event["title"], "Commande à l'instant")
        self.assertEqual(event["detail"], "Sac wax")
        self.assertNotIn(str(order.pk), [event["id"], event["text"]])
        raw = json.dumps(events)
        for secret in ("Fatoumata", "Diallo", "70000123", "Quartier"):
            self.assertNotIn(secret, raw)

    def test_old_or_cancelled_orders_are_not_events(self) -> None:
        old = self._order("evt-old")
        Order.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        cancelled = self._order("evt-cancel")
        Order.objects.filter(pk=cancelled.pk).update(status=OrderStatus.CANCELLED)
        self.assertEqual(self._feed()["events"], [])


class SaleBubblePageTests(SaleFeedFixture):
    def _html(self):
        cache.clear()
        return self.client.get(
            reverse("public_flash_sale", kwargs={"slug": self.sale.public_slug})
        ).content.decode()

    def test_countdown_stays_at_the_top(self) -> None:
        html = self._html()
        top = html.index('class="hf-top sticky top-0')
        self.assertLess(top, html.index("Ferme dans"))

    def test_order_drawer_tells_the_bubbles_to_hide(self) -> None:
        self.assertIn("hf-order-entry", self._html())

    def test_bubbles_have_their_own_background(self) -> None:
        # F-269 : sans fond, le texte se melait au libelle du bouton passe dessous.
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        rule = css.split(".hf-feed-msg {", 1)[1].split("}", 1)[0]
        self.assertIn("background: #fff;", rule)

    def test_bubbles_never_take_the_touch(self) -> None:
        # Garde-fou ; le clic reel est verifie par scripts/captures_fil_vente.py.
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        self.assertIn(".hf-feed, .hf-feed * { pointer-events: none; }", css)
        self.assertNotIn("pointer-events: auto", css)
