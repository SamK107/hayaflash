"""Accroches a l'ecran : « Publier ma vente » et page de vente (spec lot F § 3)."""

from __future__ import annotations

from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.forms_assisted import AssistedSaleForm
from flash_sales.models import FlashSale, SaleHeadline
from flash_sales.tests_assisted_view import FormBase
from flash_sales.tests_rules import _future_day
from products.services.crud import attach_product_to_sale, create_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True)
ASSISTED_ONLY = override_settings(HAYAFLASH_ASSISTED_SALE=True)


@ON
class HeadlineFormTests(FormBase):
    def _clean_title(self, **extra):
        form = self._form(**extra)
        self.assertTrue(form.is_valid(), form.errors)
        return form.cleaned_data["title"]

    def test_first_sale_gets_the_first_headline(self):
        self.assertEqual(self._form().initial["title"], "À ne pas rater")
        self.assertEqual(self._clean_title(), "À ne pas rater")

    def test_each_sale_takes_the_next_one(self):
        self._sale(start=_future_day(4), title="À ne pas rater")
        self.assertEqual(self._clean_title(), "Choisis pour toi")
        self._sale(start=_future_day(5), title="Choisis pour toi")
        # Un titre ecrit a la main ne fait pas repartir la liste.
        self._sale(start=_future_day(6), title="Mes sacs")
        self.assertEqual(self._clean_title(), "Fais-toi plaisir")

    def test_written_title_is_kept(self):
        self.assertEqual(self._clean_title(title="Mes beaux sacs"), "Mes beaux sacs")

    def test_written_title_identical_to_the_list_is_kept(self):
        text = "Trouve ta paire"  # fausse pour une vente de mode
        self.assertEqual(self._clean_title(title=text, title_typed="1"), text)
        self.assertEqual(self._clean_title(title=text), "À ne pas rater")

    def test_false_choice_is_replaced_and_length_still_checked(self):
        SaleHeadline.objects.filter(text="Spécial week-end").update(position=1)
        start = _future_day(3).replace(hour=10)
        while timezone.localtime(start).weekday() != 1:
            start += timedelta(days=1)
        local = timezone.localtime(start).strftime("%Y-%m-%dT%H:%M")
        self.assertEqual(
            self._clean_title(when="autre", start_time=local, title="Spécial week-end"),
            "À ne pas rater",
        )
        form = self._form(title="x" * 33, title_typed="1")
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_line_breaks_are_removed(self):
        self.assertEqual(self._clean_title(title="Mes\r\nsacs", title_typed="1"), "Mes sacs")

    def test_empty_list_brings_back_lot_b_titles(self):
        SaleHeadline.objects.all().delete()
        self.assertEqual(self._form().initial["title"], "La mode en vente")

    def test_redo_takes_a_new_headline_and_sees_the_products(self):
        source = self._sale(start=_future_day(4), title="À ne pas rater")
        product = create_product(owner=self.seller, name="Sac", price=8000, stock=3)
        attach_product_to_sale(flash_sale=source, product=product, promo_price=5000)
        form = AssistedSaleForm(seller=self.seller, source_sale=source)
        self.assertEqual(form.initial["title"], "Choisis pour toi")
        self.assertIn("Prix en baisse", form.proposals_for("autre"))
        self.assertNotIn("Prix en baisse", AssistedSaleForm(seller=self.seller).proposals_for("autre"))


class HeadlineCreateScreenTests(FormBase):
    def _page(self):
        response = self.client.get(reverse("flash_sales:create"))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    @ON
    def test_one_card_with_arrows(self):
        html = self._page()
        self.assertIn('aria-label="Accroche précédente"', html)
        self.assertIn('aria-label="Accroche suivante"', html)
        self.assertIn("<textarea id=\"id_title\" name=\"title\"", html)
        self.assertNotIn("Autres idées", html)
        self.assertNotIn("Notre vente", html)
        self.assertNotIn("À vendre :", html)

    @ON
    def test_admin_text_is_escaped(self):
        SaleHeadline.objects.create(text="</script><b>x", position=1)
        html = self._page()
        self.assertNotIn("</script><b>x", html)

    @ON
    def test_publishing_saves_the_headline_in_the_title(self):
        response = self.client.post(reverse("flash_sales:create"), self._data())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(FlashSale.objects.get().title, "À ne pas rater")

    def test_switch_off_keeps_the_lot_b_screen(self):
        with ASSISTED_ONLY:
            html = self._page()
        self.assertIn("Autres idées", html)
        self.assertIn("La mode en vente", html)
        self.assertNotIn("hf-headline", html)
        self.assertNotIn("title_typed", html)
        self.assertNotIn('"headlines"', html)
        with override_settings(HAYAFLASH_HEADLINES=True):
            self.assertNotIn("hf-headline", self._page())
