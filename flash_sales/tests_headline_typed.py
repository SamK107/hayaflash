"""Un titre ecrit a la main n'est jamais remplace, meme identique a une accroche."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from flash_sales.models import FlashSale, SaleHeadline
from flash_sales.services.headlines import replacement_notice
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_assisted_view import FormBase
from flash_sales.tests_rules import _future_day
from products.services.crud import attach_product_to_sale, create_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True)
TYPED = "flash_sale.title_typed"
# Fausse tant qu'aucun produit n'a de prix barre : le moindre produit la remplacerait.
FALSE_TEXT = "Prix en baisse"


class TypedBase(FormBase):
    def _add_product(self, sale):
        with self.captureOnCommitCallbacks(execute=True):
            product = create_product(owner=self.seller, name="Sac", price=8000, stock=3)
            attach_product_to_sale(flash_sale=sale, product=product)

    def _title(self, sale):
        sale.refresh_from_db()
        return sale.title

    def _publish(self, query="", **data):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("flash_sales:create") + query, self._data(**data))
        self.assertEqual(response.status_code, 302)
        return FlashSale.objects.latest("pk")

    def _edit(self, sale, title):
        data = {
            "title": title,
            "description": "",
            "start_time": timezone.localtime(sale.start_time).strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
            "delivery_zone": "",
        }
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("flash_sales:edit", args=[sale.pk]), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))

    def _turn(self, sale, direction="next"):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("flash_sales:headline", args=[sale.pk]), {"direction": direction})

    def _listed_sale(self, title="À ne pas rater"):
        return self._sale(start=_future_day(3).replace(hour=14), title=title)


@ON
class TypedTitleTests(TypedBase):
    def test_publish_screen(self):
        sale = self._publish(title=FALSE_TEXT, title_typed="1")
        self._add_product(sale)
        self.assertEqual(self._title(sale), FALSE_TEXT)
        self.assertEqual(replacement_notice(sale), "")

    def test_redo_last_sale(self):
        source = self._listed_sale()
        self._add_product(source)
        sale = self._publish("?refaire=1", title=FALSE_TEXT, title_typed="1")
        self._add_product(sale)
        self.assertEqual(self._title(sale), FALSE_TEXT)

    def test_edit_screen(self):
        sale = self._listed_sale()
        self._edit(sale, FALSE_TEXT)
        self._add_product(sale)
        self.assertEqual(self._title(sale), FALSE_TEXT)

    def test_edit_without_touching_the_title_keeps_the_rule(self):
        sale = self._listed_sale(FALSE_TEXT)
        self._edit(sale, FALSE_TEXT)
        self.assertNotEqual(self._title(sale), FALSE_TEXT)
        self.assertFalse(AuditLog.objects.filter(action=TYPED).exists())

    def test_arrows_give_back_the_normal_rule(self):
        sale = self._publish(title="À ne pas rater", title_typed="1")
        self._turn(sale)
        self._turn(sale, "prev")
        self.assertEqual(self._title(sale), "À ne pas rater")
        SaleHeadline.objects.filter(text="À ne pas rater").update(condition="struck_price")
        self._add_product(sale)
        self.assertNotEqual(self._title(sale), "À ne pas rater")

    def test_no_replacement_notice_after_a_voluntary_choice(self):
        sale = self._listed_sale(FALSE_TEXT)
        self._add_product(sale)
        replaced = self._title(sale)
        self.assertIn(FALSE_TEXT, replacement_notice(sale))
        self._turn(sale)
        self._turn(sale, "prev")
        self.assertEqual(self._title(sale), replaced)
        self.assertEqual(replacement_notice(sale), "")

    def test_nothing_recorded_when_the_switch_is_off(self):
        sale = self._listed_sale()
        with override_settings(HAYAFLASH_HEADLINES=False):
            self._edit(sale, FALSE_TEXT)
            self._publish(title=FALSE_TEXT, title_typed="1")
        self.assertFalse(AuditLog.objects.filter(action=TYPED).exists())


@ON
class OneCheckTests(TypedBase):
    def test_one_check_per_sale_and_transaction(self):
        sale = self._listed_sale()
        with patch("flash_sales.signals.replace_false_headline_safely") as check:
            with self.captureOnCommitCallbacks(execute=True):
                product = create_product(owner=self.seller, name="Sac", price=8000, stock=3)
                attach_product_to_sale(flash_sale=sale, product=product)
                product.price = 7000
                product.save()
                sale.end_time += timedelta(minutes=5)
                sale.save()
            check.assert_called_once_with(sale.pk)
            # Transaction suivante : de nouveau un controle.
            with self.captureOnCommitCallbacks(execute=True):
                product.price = 6000
                product.save()
            self.assertEqual(check.call_count, 2)


@ON
class PickedAfterErrorTests(TypedBase):
    def test_the_arrow_choice_survives_a_form_error(self):
        response = self.client.post(
            reverse("flash_sales:create"),
            self._data(title="Fais-toi plaisir", title_picked="1", delivery_zone="x" * 500),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.context["assist_data"]["picked"], True)
        self.assertContains(response, 'name="title_picked" value="1"')


class TextTests(FormBase):
    def test_spaces_are_normalized(self):
        headline = SaleHeadline(text="  Mes \t beaux   sacs ")
        headline.full_clean()
        self.assertEqual(headline.text, "Mes beaux sacs")
        self.assertEqual(SaleHeadline.objects.create(text="Un   sac").text, "Un sac")

    def test_admin_column_label(self):
        from django.contrib import admin

        model_admin = admin.site._registry[SaleHeadline]
        self.assertEqual(model_admin.row_label.short_description, "Fiche")


@ON
class TypedByTheTeamTests(AdminBase):
    """Saisie assistee et admin : le titre y est aussi ecrit a la main."""

    def test_admin_title_change(self):
        start = _future_day(3).replace(hour=14)
        sale = self._existing(start, title="Vente")
        response = self.change(sale, title=FALSE_TEXT)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))
        entry = AuditLog.objects.get(action=TYPED, entity_id=sale.pk)
        self.assertEqual(entry.metadata["title"], FALSE_TEXT)

    def test_assisted_entry(self):
        start = timezone.localtime(_future_day(3).replace(hour=14))
        response = self.client.post(
            reverse("assist:start", args=[self.seller.pk]),
            {
                "title": FALSE_TEXT,
                "start_time": start.strftime("%Y-%m-%dT%H:%M"),
                "duration_preset": "60",
                "whatsapp_ref": "WhatsApp 27/12",
            },
        )
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))
        self.assertTrue(AuditLog.objects.filter(action=TYPED).exists())
