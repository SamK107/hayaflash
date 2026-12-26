"""Ajustements de la vente assistee : titre, ecran, Refaire (spec lot B § 7.1 a 7.5)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.forms_assisted import AssistedSaleForm
from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.phrases import moment_for, sale_day
from flash_sales.tests_assisted_view import FormBase, _local
from flash_sales.tests_rules import _future_day
from products.services.crud import attach_product_to_sale, create_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)
PAST = "Cette heure est passée. Choisis une autre heure."


def at(day, hour, minute=0):
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))


class NightTests(SimpleTestCase):
    def test_moment_limits(self):
        cases = [(0, 0, "soir"), (4, 59, "soir"), (5, 0, "matin"), (11, 59, "matin"),
                 (12, 0, "journee"), (16, 59, "journee"), (17, 0, "soir"), (23, 59, "soir")]
        for hour, minute, expected in cases:
            with self.subTest(hour=hour, minute=minute):
                self.assertEqual(moment_for(at(21, hour, minute)), expected)

    def test_the_night_belongs_to_the_evening_before(self):
        self.assertEqual(sale_day(at(22, 0, 30)), at(21, 12).date())
        self.assertEqual(sale_day(at(22, 4, 59)), at(21, 12).date())
        self.assertEqual(sale_day(at(22, 5, 0)), at(22, 12).date())


class TitleDayTests(FormBase):
    """Jour du titre et « ce soir » ; jamais « demain »."""

    def _first(self, now, start):
        with patch("django.utils.timezone.now", return_value=now):
            form = AssistedSaleForm(seller=self.seller)
            return form.proposals_for(_local(start), start)[0]

    def test_titles(self):
        cases = [
            (at(21, 23, 0), at(22, 1, 0), "La mode de ce soir"),
            (at(22, 0, 30), at(22, 1, 0), "La mode de ce soir"),
            (at(21, 10, 0), at(22, 1, 0), "La mode de ce soir"),
            (at(22, 3, 0), at(22, 20, 0), "La mode de ce soir"),
            (at(22, 3, 0), at(22, 9, 0), "La mode de ce matin"),
            (at(21, 10, 0), at(23, 1, 0), "La mode de mardi soir"),
            (at(21, 10, 0), at(27, 20, 0), "La mode de dimanche soir"),
            (at(21, 10, 0), at(22, 9, 0), "La mode de mardi matin"),
        ]
        for now, start, expected in cases:
            with self.subTest(now=now, start=start):
                self.assertEqual(self._first(now, start), expected)


class PastHourTests(FormBase):
    def test_stale_button(self):
        form = self._form(when=_local(timezone.now() - timedelta(minutes=2)))
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["when"], [PAST])

    def test_other_hour_in_the_past(self):
        for delta in (timedelta(minutes=2), timedelta(days=3)):
            form = self._form(when="autre", start_time=_local(timezone.now() - delta))
            self.assertFalse(form.is_valid())
            self.assertEqual(form.errors["start_time"], [PAST])


@ON
class SimpleScreenTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def _html(self, url=None):
        return self.client.get(url or self.url).content.decode()

    def test_exact_texts(self):
        html = self._html()
        for text in ("Autre heure", "Description (pas obligatoire)", "Publier ma vente", "Autres idées"):
            self.assertIn(text, html)
        self.assertNotIn("facultative", html)

    def test_other_ideas_are_hidden_until_asked(self):
        html = self._html()
        block = re.search(r"<details class=\"hf-sa-ideas\"([^>]*)>(.*?)</details>", html, re.S)
        self.assertIsNotNone(block)
        self.assertNotIn("open", block.group(1))
        self.assertIn("<summary", block.group(2))
        self.assertIn("Autres idées", block.group(2))
        self.assertIn("Notre vente mode", block.group(2))
        # Un seul titre hors du bloc cache.
        visible = html.replace(block.group(0), "").split('id="hf-assist-data"')[0]
        self.assertNotIn("Notre vente mode", visible)

    def test_buttons_carry_icons(self):
        html = self._html()
        for slot in re.findall(r'<label class="hf-sa-slot">(.*?)</label>', html, re.S):
            self.assertIn("data-lucide=", slot)
        for pattern in (r'<button type="submit" class="hf-sa-publish">(.*?)</button>',
                        r'<summary class="hf-sa-idea">(.*?)</summary>'):
            self.assertIn("data-lucide=", re.search(pattern, html, re.S).group(1))


@ON
class RedoAdjustmentTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def setUp(self):
        super().setUp()
        self.source = self._sale(
            start=timezone.now() - timedelta(days=3),
            status=FlashSaleStatus.COMPLETED,
            title="Mes robes",
            description="Texte à moi",
        )
        self.full = self._product("Robe", stock=4)
        self.empty = self._product("Sac", stock=0)
        self.hidden = self._product("Caché", stock=0, is_active=False)

    def _product(self, name, *, stock, is_active=True):
        product = create_product(owner=self.seller, name=name, price=5000, stock=stock)
        if not is_active:
            product.is_active = False
            product.save()
        attach_product_to_sale(flash_sale=self.source, product=product)
        return product

    def test_main_button_comes_first_with_product_photos(self):
        html = self.client.get(self.url).content.decode()
        card = re.search(r'<a class="hf-sa-redo[^"]*" href="\?refaire=1">(.*?)</a>', html, re.S)
        self.assertIsNotNone(card)
        self.assertLess(card.start(), html.index("Quand ?"))
        self.assertEqual(len(re.findall(r'class="hf-sa-photo[ "]', card.group(1))), 2)
        self.assertIn("Épuisé", card.group(1))
        self.assertIn("Robe", card.group(1))
        self.assertNotIn("Caché", card.group(1))

    def test_sold_out_is_announced_before_publishing_and_does_not_block(self):
        html = self.client.get(self.url + "?refaire=1").content.decode()
        self.assertIn("1 produit épuisé.", html)
        self.assertLess(html.index("1 produit épuisé."), html.index("Publier ma vente"))
        resp = self.client.post(self.url + "?refaire=1", self._data(title=""))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(FlashSale.objects.count(), 2)

    def test_no_sold_out_line_without_redo(self):
        self.assertNotIn("produit épuisé", self.client.get(self.url).content.decode())

    def test_title_is_always_recreated_and_manual_description_copied(self):
        form = self.client.get(self.url + "?refaire=1").context["form"]
        self.assertNotEqual(form["title"].value(), "Mes robes")
        start = _future_day(4).replace(hour=10)
        self.client.post(self.url + "?refaire=1", self._data(when="autre", start_time=_local(start),
                                                             title=form["title"].value(),
                                                             description=form["description"].value()))
        sale = FlashSale.objects.latest("pk")
        self.assertEqual(sale.title, "La mode en vente")
        self.assertEqual(sale.description, "Texte à moi")
        self.assertFalse(sale.description_auto)

    def test_long_old_title_posted_again_is_refused(self):
        form = self._form(source=self.source, title="Un tres long titre repris de la vente passee")
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)


@ON
class DescriptionLockTests(FormBase):
    """§ 7.2 : un texte ecrit par la vendeuse n'est jamais ecrase ; champ range."""

    def test_manual_text_survives_products_added_repriced_and_removed(self):
        sale = self._sale(start=_future_day(5).replace(hour=10), description="Mes robes")
        with self.captureOnCommitCallbacks(execute=True):
            product = create_product(owner=self.seller, name="Robe", price=5000, stock=2)
            link = attach_product_to_sale(flash_sale=sale, product=product)
        with self.captureOnCommitCallbacks(execute=True):
            link.promo_price = 3000
            link.save()
        with self.captureOnCommitCallbacks(execute=True):
            link.delete()
        sale.refresh_from_db()
        self.assertEqual(sale.description, "Mes robes")

    def test_description_field_is_inside_more_options(self):
        html = self.client.get(reverse("flash_sales:create")).content.decode()
        options = re.search(r'<details class="hf-sa-more".*?</details>', html, re.S).group(0)
        self.assertIn('name="description"', options)
        self.assertEqual(html.count('name="description"'), options.count('name="description"') + html.count('<meta name="description"'))
