"""Accroches a l'ecran : « Publier ma vente » et page de vente (spec lot F § 3)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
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


def _unreadable():
    return patch.object(SaleHeadline.objects, "all", side_effect=DatabaseError("illisible"))


@ON
class UnreadableListTests(FormBase):
    """Liste illisible : titres du lot B, jamais d'erreur a la publication."""

    def test_publishing_still_works(self):
        with _unreadable(), self.assertLogs("flash_sales.services.headlines", level="ERROR"):
            self.assertEqual(self._form().initial["title"], "La mode en vente")
            self.assertEqual(self.client.get(reverse("flash_sales:create")).status_code, 200)
            response = self.client.post(reverse("flash_sales:create"), self._data())
        self.assertEqual(response.status_code, 302)
        self.assertTrue(FlashSale.objects.get().title.startswith("La mode"))

    def test_sale_page_and_arrows(self):
        sale = self._sale(start=_future_day(3).replace(hour=14), title="Mes sacs")
        with _unreadable(), self.assertLogs("flash_sales.services.headlines", level="ERROR"):
            self.client.post(reverse("flash_sales:headline", args=[sale.pk]), {"direction": "next"})
            self.assertEqual(
                self.client.get(reverse("flash_sales:detail", args=[sale.pk])).status_code, 200
            )
        sale.refresh_from_db()
        self.assertEqual(sale.title, "Mes sacs")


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


class HeadlineDetailTests(FormBase):
    def setUp(self):
        super().setUp()
        self.sale = self._sale(start=_future_day(3).replace(hour=14), title="À ne pas rater")
        self.url = reverse("flash_sales:headline", args=[self.sale.pk])
        self.detail = reverse("flash_sales:detail", args=[self.sale.pk])

    def _title(self):
        self.sale.refresh_from_db()
        return self.sale.title

    @ON
    def test_arrows_change_the_title_but_not_the_link(self):
        slug = self.sale.public_slug
        html = self.client.get(self.detail).content.decode()
        self.assertIn('aria-label="Accroche suivante"', html)
        response = self.client.post(self.url, {"direction": "next"})
        self.assertRedirects(response, self.detail)
        self.assertEqual(self._title(), "Choisis pour toi")
        self.client.post(self.url, {"direction": "prev"})
        self.assertEqual(self._title(), "À ne pas rater")
        self.assertEqual(self.sale.public_slug, slug)

    @ON
    def test_struck_price_offered_once_products_are_there(self):
        product = create_product(owner=self.seller, name="Sac", price=8000, stock=3)
        attach_product_to_sale(flash_sale=self.sale, product=product, promo_price=5000)
        seen = set()
        for _ in range(12):
            self.client.post(self.url, {"direction": "next"})
            seen.add(self._title())
        self.assertIn("Prix en baisse", seen)

    @ON
    def test_get_changes_nothing(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self._title(), "À ne pas rater")

    @ON
    def test_other_shop_and_ended_sale(self):
        from django.contrib.auth import get_user_model

        from accounts.models import SellerProfile

        ended = self._sale(start=timezone.now() - timedelta(days=2), title="À ne pas rater")
        self.client.post(reverse("flash_sales:headline", args=[ended.pk]), {"direction": "next"})
        ended.refresh_from_db()
        self.assertEqual(ended.title, "À ne pas rater")

        user = get_user_model().objects.create_user(phone="+22370000077", password="x", display_name="W")
        SellerProfile.objects.create(user=user)
        self.client.force_login(user)
        self.assertEqual(self.client.post(self.url, {"direction": "next"}).status_code, 404)

    @ON
    def test_suspended_shop_is_read_only(self):
        self.seller.is_active = False
        self.seller.save()
        self.assertEqual(self.client.post(self.url, {"direction": "next"}).status_code, 403)
        self.assertEqual(self._title(), "À ne pas rater")
        self.assertNotIn("hf-headline", self.client.get(self.detail).content.decode())

    @ON
    def test_replacement_message_on_the_sale_page(self):
        self.sale.title = "Spécial week-end"
        self.sale.save(update_fields=["title"])
        start = self.sale.start_time
        while timezone.localtime(start).weekday() != 1:
            start += timedelta(days=1)
        with self.captureOnCommitCallbacks(execute=True):
            self.sale.start_time, self.sale.end_time = start, start + timedelta(hours=1)
            self.sale.save()
        response = self.client.get(self.detail)
        self.assertContains(
            response,
            f"L&#x27;accroche « Spécial week-end » n&#x27;était plus vraie : remplacée par « {self._title()} ».",
        )

    def test_switch_off(self):
        with ASSISTED_ONLY:
            self.assertNotIn("hf-headline", self.client.get(self.detail).content.decode())
            self.assertEqual(self.client.post(self.url, {"direction": "next"}).status_code, 404)
        self.assertEqual(self._title(), "À ne pas rater")
