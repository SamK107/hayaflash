"""Corrections apres revue des ajustements du lot B (spec § 8)."""

from __future__ import annotations

import io
import re
from unittest import mock
from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from analytics.services.public_pages import build_referral_loop_context
from core.sitemaps import FlashSaleSitemap
from flash_sales.models import FlashSale, FlashSaleStatus, MarketWindow, SaleInterest
from flash_sales.services.assisted import upcoming_slots
from flash_sales.services.phrases import is_today
from flash_sales.tasks import auto_open_scheduled_sales
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_assisted_view import FormBase, _proposal
from flash_sales.tests_rules import RulesBase, _future_day, _set_plan
from products.services.crud import attach_product_to_sale, create_product
from products.services.images import add_product_image
from studio.views import _share_info
from subscriptions.models import Plan

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)
SIX_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


def at(day, hour, minute=0):
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))  # le 21 est un lundi


def _labels(now):
    return [label for _, label, _ in upcoming_slots(now)]


def _window(start, end, **kw):
    return MarketWindow.objects.create(start_time=time(start), end_time=time(end), **kw)


class GridCleanTests(RulesBase):
    def _clean(self, **kw):
        MarketWindow(**{"start_time": time(17), "end_time": time(0), **kw}).full_clean()

    def test_inactive_row_may_have_no_day(self):
        days = dict.fromkeys((*SIX_DAYS, "sunday"), False)
        self._clean(is_active=False, **days)
        with self.assertRaises(ValidationError):
            self._clean(**days)

    def test_proposed_hour_leaves_fifteen_minutes(self):
        self._clean(proposed_time=time(23, 45))
        self._clean(start_time=time(9), end_time=time(12), proposed_time=time(11, 45))
        for kw in (
            {"proposed_time": time(23, 46)},
            {"start_time": time(9), "end_time": time(12), "proposed_time": time(11, 46)},
            {"start_time": time(9), "end_time": time(9, 10)},  # vide = ouverture
        ):
            with self.subTest(**kw), self.assertRaisesMessage(ValidationError, "15 minutes"):
                self._clean(**kw)


class SlotLabelTests(RulesBase):
    def test_weekly_window_dates_the_farther_sundays(self):
        _window(17, 0, proposed_time=time(20), **dict.fromkeys(SIX_DAYS, False))
        self.assertEqual(_labels(at(21, 10)), ["Dimanche 20 h", "Dimanche 3, 20 h", "Dimanche 10, 20 h"])
        self.assertEqual(_labels(at(27, 10)), ["Ce soir 20 h", "Dimanche 3, 20 h", "Dimanche 10, 20 h"])

    def test_one_in_the_morning_seen_after_midnight(self):
        _window(0, 3, proposed_time=time(1))
        self.assertEqual(_labels(at(22, 0, 30)), ["Ce soir 1 h", "Mardi soir 1 h", "Mercredi soir 1 h"])
        self.assertEqual(_labels(at(21, 23)), ["Ce soir 1 h", "Demain soir 1 h", "Mercredi soir 1 h"])
        self.assertEqual(_labels(at(21, 10))[0], "Ce soir 1 h")

    def test_title_and_button_agree_after_midnight(self):
        self.assertTrue(is_today(at(22, 1), at(22, 0, 30)))
        self.assertFalse(is_today(at(23, 1), at(22, 0, 30)))
        self.assertTrue(is_today(at(22, 20), at(22, 0, 30)))

    def test_every_label_is_distinct(self):
        _window(0, 3, proposed_time=time(1))
        _window(9, 12)
        _window(17, 0, proposed_time=time(20), **dict.fromkeys(SIX_DAYS, False))
        for day in range(21, 29):
            for hour in (0, 1, 2, 4, 5, 10, 16, 19, 20, 23):
                labels = _labels(at(day, hour, 30))
                with self.subTest(day=day, hour=hour):
                    self.assertEqual(len(set(labels)), len(labels), labels)


class ListingBase(RulesBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        _set_plan(self.seller, Plan.PRO)
        now = timezone.now()
        self.live = self._sale(start=now - timedelta(minutes=5), title="Vide en direct")
        self.soon = self._sale(start=now + timedelta(hours=2), title="Vide bientôt")

    def _fill(self, *sales):
        product = create_product(owner=self.seller, name="Robe", price=5000, stock=3)
        for sale in sales:
            attach_product_to_sale(flash_sale=sale, product=product)
        return product


class SitemapAndApiTests(ListingBase):
    def _listed(self):
        cache.clear()
        api = [item["title"] for item in self.client.get("/api/v1/flash-sales/").json()]
        sitemap = {s.pk for s in FlashSaleSitemap().items()}  # pas de gabarit en test
        return api, [s.pk in sitemap for s in (self.live, self.soon)]

    def test_switch_off_unchanged(self):
        self.assertEqual(self._listed(), (["Vide en direct", "Vide bientôt"], [True, True]))

    @ON
    def test_empty_sales_left_out(self):
        self.assertEqual(self._listed(), ([], [False, False]))
        self._fill(self.live)
        self.assertEqual(self._listed(), (["Vide en direct"], [True, False]))


class OtherSurfacesTests(ListingBase):
    """Partage HayaStudio et « autres ventes » apres commande."""

    def _share(self):
        creation = SimpleNamespace(sale=self.soon, shop_id=self.seller.pk)
        return _share_info(RequestFactory().get("/"), creation)

    def test_studio_share(self):
        self.assertIn(self.soon.public_slug, self._share()["url"])
        with ON:
            self.assertIsNone(self._share())
            self._fill(self.soon)
            self.assertIn(self.soon.public_slug, self._share()["url"])

    def test_other_sales_after_an_order(self):
        current = self._sale(start=timezone.now() - timedelta(minutes=10), title="Commandée")
        product = self._fill(current)

        def others():
            context = build_referral_loop_context(
                RequestFactory().get("/"), flash_sale_id=current.pk, product_id=product.pk
            )
            return [sale["title"] for sale in context["other_sales"]]

        self.assertEqual(others(), ["Vide en direct"])
        with ON:
            self.assertEqual(others(), [])
            self._fill(self.live)
            self.assertEqual(others(), ["Vide en direct"])


class InterestsQueryTests(ListingBase):
    def _sql(self):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(reverse("flash_sales:interests")).status_code, 200)
        return [q["sql"] for q in ctx.captured_queries]

    def test_switch_off_adds_no_query(self):
        SaleInterest.objects.create(flash_sale=self.live, phone="+22370112233")
        FlashSale.objects.update(status=FlashSaleStatus.CLOSED)  # aucune vente programmee
        sql = self._sql()
        ids_only = [q for q in sql if re.match(r'SELECT "flash_sales_flashsale"\."id"( AS \S+)? FROM', q)]
        self.assertEqual(ids_only, [])
        scheduled = [q for q in sql if '"flash_sales_flashsale"."status" = \'scheduled\'' in q]
        self.assertEqual(len(scheduled), 1, scheduled)


@ON
class AdminGoLiveTests(AdminBase):
    MESSAGE = "sans produit actif"

    def setUp(self):
        super().setUp()
        self.start = _future_day(5).replace(hour=10)
        self.sale = self._existing(self.start)

    def _inline(self, data, product, *, pk=None, delete=False):
        prefix = "flash_sale_products"
        data.update({f"{prefix}-TOTAL_FORMS": "1", f"{prefix}-INITIAL_FORMS": "1" if pk else "0"})
        data.update(
            {
                f"{prefix}-0-product": str(product.pk),
                f"{prefix}-0-display_order": "0",
                f"{prefix}-0-is_active": "on",
                f"{prefix}-0-flash_sale": str(self.sale.pk),
                f"{prefix}-0-id": str(pk or ""),
            }
        )
        if delete:
            data[f"{prefix}-0-DELETE"] = "on"

    def _post(self, **inline):
        data = self._form_data(
            start=self.sale.start_time, end=self.sale.end_time, owner=self.seller,
            status=FlashSaleStatus.LIVE, title="Vente",
        )
        if inline:
            self._inline(data, **inline)
        resp = self.client.post(reverse("admin:flash_sales_flashsale_change", args=[self.sale.pk]), data)
        self.sale.refresh_from_db()
        return resp

    def _product(self, **kw):
        product = create_product(owner=self.seller, name="Robe", price=5000, stock=3)
        for key, value in kw.items():
            setattr(product, key, value)
        product.save()
        return product

    def test_live_refused_without_active_product(self):
        self.assertContains(self._post(), self.MESSAGE)
        self.assertEqual(self.sale.status, FlashSaleStatus.SCHEDULED)
        self.assertContains(self._post(product=self._product(is_active=False)), self.MESSAGE)
        self.assertEqual(self.sale.status, FlashSaleStatus.SCHEDULED)

    def test_live_refused_when_the_only_product_is_removed_at_the_same_time(self):
        product = self._product()
        link = attach_product_to_sale(flash_sale=self.sale, product=product)
        self.assertContains(self._post(product=product, pk=link.pk, delete=True), self.MESSAGE)
        self.assertEqual(self.sale.status, FlashSaleStatus.SCHEDULED)

    def test_live_accepted_with_a_product_added_in_the_same_save(self):
        self.assertEqual(self._post(product=self._product()).status_code, 302)
        self.assertEqual(self.sale.status, FlashSaleStatus.LIVE)

    def test_add_a_live_sale_refused(self):
        resp = self.add(start=_future_day(7).replace(hour=10), status=FlashSaleStatus.LIVE)
        self.assertContains(resp, self.MESSAGE)

    @override_settings(HAYAFLASH_ASSISTED_SALE=False)
    def test_switch_off_unchanged(self):
        self.assertEqual(self._post().status_code, 302)
        self.assertEqual(self.sale.status, FlashSaleStatus.LIVE)


@ON
class RedoSourceTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def setUp(self):
        super().setUp()
        self.full = self._sale(
            start=timezone.now() - timedelta(days=5), status=FlashSaleStatus.COMPLETED, title="Avec robe"
        )
        self.product = create_product(owner=self.seller, name="Robe", price=5000, stock=3)
        attach_product_to_sale(flash_sale=self.full, product=self.product)

    def test_latest_sale_without_product_is_skipped(self):
        self._sale(start=timezone.now() - timedelta(days=1), status=FlashSaleStatus.COMPLETED)
        resp = self.client.get(self.url + "?refaire=1")
        self.assertEqual(resp.context["source"], self.full)
        self.assertContains(resp, "Refaire ma dernière vente")

    def test_not_offered_when_no_sale_has_a_product(self):
        self.product.is_active = False
        self.product.save()
        resp = self.client.get(self.url + "?refaire=1")
        self.assertIsNone(resp.context["source"])
        self.assertNotContains(resp, "Refaire ma dernière vente")

    def test_photo_is_rendered(self):
        buffer = io.BytesIO()
        Image.new("RGB", (400, 400), "red").save(buffer, "JPEG")
        media = add_product_image(
            product=self.product,
            image_file=SimpleUploadedFile("robe.jpg", buffer.getvalue(), content_type="image/jpeg"),
        )
        html = self.client.get(self.url).content.decode()
        card = re.search(r'<a class="hf-sa-redo[^"]*" href="\?refaire=1">(.*?)</a>', html, re.S).group(1)
        img = re.search(r"<img [^>]*>", card)
        self.assertIsNotNone(img, card)
        self.assertRegex(img.group(0), r'src="[^"]+"')
        self.assertIn(f'data-full="{media.file.url}"', img.group(0))
        self.assertIn('alt="Robe"', img.group(0))


@ON
class RedoTitleTests(FormBase):
    """Horloge figee un mardi : un dimanche, le titre propose pour le lendemain
    etait justement « La mode de lundi matin », l'ancien titre du test."""

    url = RedoSourceTests.url

    def setUp(self):
        clock = mock.patch(
            "django.utils.timezone.now",
            return_value=timezone.make_aware(datetime(2027, 1, 5, 10, 0)),
        )
        clock.start()
        self.addCleanup(clock.stop)
        super().setUp()
        self.full = self._sale(
            start=timezone.now() - timedelta(days=5),
            status=FlashSaleStatus.COMPLETED,
            title="La mode de lundi matin",
        )
        product = create_product(owner=self.seller, name="Robe", price=5000, stock=3)
        attach_product_to_sale(flash_sale=self.full, product=product)

    def test_title_is_rebuilt_for_the_new_day(self):
        screen = self.client.get(self.url + "?refaire=1").context["form"]["title"].value()
        self.client.post(self.url + "?refaire=1", self._data(title=screen))
        sale = FlashSale.objects.latest("pk")
        self.assertEqual(sale.title, _proposal("mode", self.start))
        self.assertNotIn(sale.title, ("La mode de lundi matin", "La mode en vente"))


@ON
class GridDoesNotMoveSalesTests(RulesBase):
    @override_settings(HAYAFLASH_MARKET_WINDOWS_ENABLED=True)
    def test_scheduled_sale_opens_after_the_grid_changed(self):
        _set_plan(self.seller, Plan.PRO)
        start = timezone.now() - timedelta(minutes=1)
        sale = self._sale(start=start)
        later = (timezone.localtime(start) + timedelta(hours=3)).hour
        MarketWindow.objects.create(
            start_time=time(later), end_time=time(later, 30), proposed_time=time(later)
        )
        auto_open_scheduled_sales()
        sale.refresh_from_db()
        self.assertEqual(
            (sale.status, sale.start_time, sale.end_time),
            (FlashSaleStatus.LIVE, start, start + timedelta(hours=1)),
        )
