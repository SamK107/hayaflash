"""Vente sans produit actif : ni partage, ni ouverture, ni liste publique
(spec lot B § 7.6 et § 7.7 points 3, 5, 6)."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.messages import get_messages
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from analytics.services.market import compute_market_snapshot
from flash_sales.market_entry import compute_market_entry
from flash_sales.models import FlashSaleStatus, SaleInterest
from flash_sales.tests_rules import RulesBase, _set_plan
from products.services.crud import attach_product_to_sale, create_product
from subscriptions.models import Plan

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)


class EmptyBase(RulesBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        _set_plan(self.seller, Plan.PRO)
        self.seller.business_name = "Chez Awa"
        self.seller.save()
        now = timezone.now()
        self.live = self._sale(start=now - timedelta(minutes=5), title="Vide en direct")
        self.soon = self._sale(start=now + timedelta(hours=2), title="Vide bientôt")
        self.ended = self._sale(
            start=now - timedelta(minutes=90), title="Vide finie", status=FlashSaleStatus.CLOSED,
        )
        self.ended.end_time = now - timedelta(minutes=30)
        self.ended.save()

    def _fill(self, *sales, is_active=True, linked=True):
        product = create_product(owner=self.seller, name="Robe", price=5000, stock=3)
        if not is_active:
            product.is_active = False
            product.save()
        for sale in sales:
            attach_product_to_sale(flash_sale=sale, product=product, is_active=linked)
        cache.clear()
        return product

    def _get(self, name, *args):
        return self.client.get(reverse(name, args=args)).content.decode()


class SellerSharingTests(EmptyBase):
    def _detail(self, sale=None):
        return self._get("flash_sales:detail", (sale or self.soon).pk)

    def _qr(self, sale=None):
        return self.client.get(reverse("flash_sale_qrcode", args=[(sale or self.soon).public_slug]))

    def test_switch_off_keeps_everything(self):
        self.live.delete()  # l'ouverture en avance la chevaucherait
        html = self._detail()
        for text in ("Lien de partage", "QR Code", "Ouvrir la vente", "Ouvrir la vente maintenant ?"):
            self.assertIn(text, html)
        self.assertNotIn("Ajouter mes produits", html)
        self.assertNotIn("Commencer maintenant", html)
        self.assertEqual(self._qr().status_code, 200)
        self.client.post(reverse("flash_sales:open", args=[self.soon.pk]))
        self.soon.refresh_from_db()
        self.assertEqual(self.soon.status, FlashSaleStatus.LIVE)

    @ON
    def test_empty_sale_has_no_share_and_a_big_add_button(self):
        for kwargs in ({}, {"is_active": False}, {"linked": False}):
            with self.subTest(**kwargs):
                if kwargs:
                    self._fill(self.soon, **kwargs)
                html = self._detail()
                self.assertNotIn("Lien de partage", html)
                self.assertNotIn("QR Code", html)
                self.assertNotIn(f"/f/{self.soon.public_slug}/", html)
                self.assertNotIn("Ouvrir la vente", html)
                self.assertNotIn("Commencer maintenant", html)
                self.assertIn('data-testid="add-my-products"', html)
                self.assertIn("Ajouter mes produits", html)
                self.assertIn(reverse("products:create", args=[self.soon.pk]), html)
                self.assertEqual(self._qr().status_code, 404)

    @ON
    def test_empty_sale_cannot_be_opened(self):
        resp = self.client.post(reverse("flash_sales:open", args=[self.soon.pk]), follow=True)
        self.assertEqual(
            [str(m) for m in get_messages(resp.wsgi_request)], ["Ajoute d'abord tes produits."]
        )
        self.soon.refresh_from_db()
        self.assertEqual(self.soon.status, FlashSaleStatus.SCHEDULED)

    @ON
    def test_with_a_product_share_returns_and_button_is_renamed(self):
        self.live.delete()
        self._fill(self.soon)
        html = self._detail()
        for text in ("Lien de partage", "QR Code", "Commencer maintenant",
                     "Commencer la vente maintenant ?"):
            self.assertIn(text, html)
        self.assertNotIn("Ouvrir la vente", html)
        self.assertNotIn('data-testid="add-my-products"', html)
        self.assertEqual(self._qr().status_code, 200)
        self.client.post(reverse("flash_sales:open", args=[self.soon.pk]))
        self.soon.refresh_from_db()
        self.assertEqual(self.soon.status, FlashSaleStatus.LIVE)

    @ON
    def test_finished_empty_sale_offers_neither_share_nor_add(self):
        html = self._detail(self.ended)
        self.assertNotIn("Lien de partage", html)
        self.assertNotIn('data-testid="add-my-products"', html)

    def test_public_page_share_buttons(self):
        url_name = "public_flash_sale"
        for sale in (self.live, self.soon):
            self.assertIn("Partager", self._get(url_name, sale.public_slug))
        with ON:
            for sale in (self.live, self.soon):
                self.assertNotIn("Partager", self._get(url_name, sale.public_slug))
            self._fill(self.live, self.soon)
            for sale in (self.live, self.soon):
                self.assertIn("Partager", self._get(url_name, sale.public_slug))

    def _interests(self):
        SaleInterest.objects.create(flash_sale=self.ended, phone="+22370112233", name="Fatou")
        return self._get("flash_sales:interests")

    def test_interests_page_switch_off(self):
        html = self._interests()
        self.assertIn("https://wa.me/22370112233", html)
        self.assertIn(f'href="/f/{self.ended.public_slug}/"', html)

    @ON
    def test_interests_page_offers_no_link_to_an_empty_sale(self):
        self.live.delete()  # la prochaine vente programmee est alors « soon »
        html = self._interests()
        self.assertNotIn("https://wa.me/", html)
        self.assertNotIn(f'href="/f/{self.ended.public_slug}/"', html)
        self.assertIn("Ajoute tes produits avant de prévenir tes inscrits.", html)
        self.assertIn(reverse("products:create", args=[self.soon.pk]), html)
        self._fill(self.soon, self.ended)
        html = self._get("flash_sales:interests")
        self.assertIn("https://wa.me/22370112233", html)
        self.assertIn(f'href="/f/{self.ended.public_slug}/"', html)


class PublicListingTests(EmptyBase):
    TITLES = ("Vide en direct", "Vide bientôt", "Vide finie")

    def _assert_listed(self, listed):
        cache.clear()
        market = self._get("flash_sale_calendar")
        shop = self._get("public_seller", self.seller.public_slug)
        check = self.assertIn if listed else self.assertNotIn
        for title in self.TITLES:
            check(title, market)
        for title in self.TITLES[:2]:
            check(title, shop)
        entry = compute_market_entry()
        self.assertEqual(entry["state"], "live" if listed else "idle")
        ended = [item["title"] for item in compute_market_snapshot()["recently_ended"]]
        self.assertEqual(ended, ["Vide finie"] if listed else [])

    def test_switch_off_lists_empty_sales(self):
        self._assert_listed(True)

    @ON
    def test_empty_sales_are_not_listed(self):
        self._assert_listed(False)
        self._fill(self.live, self.soon, self.ended, is_active=False)
        self._assert_listed(False)

    @ON
    def test_sales_with_a_product_are_listed(self):
        self._fill(self.live, self.soon, self.ended)
        self._assert_listed(True)

    def test_next_sale_of_an_ended_page(self):
        now = timezone.now()
        old = self._sale(start=now - timedelta(days=2), status=FlashSaleStatus.COMPLETED)
        self.live.delete()
        url = f"/f/{self.soon.public_slug}/"
        self.assertIn(url, self._get("public_flash_sale", old.public_slug))
        with ON:
            self.assertNotIn(url, self._get("public_flash_sale", old.public_slug))
