"""Une accroche devenue fausse est remplacee, par tous les chemins (spec lot F § 8)."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from flash_sales.models import FlashSaleStatus, SaleHeadline
from flash_sales.services.crud import update_flash_sale
from flash_sales.services.headlines import replace_false_headline, replacement_notice
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_rules import RulesBase, _future_day
from products.services.crud import attach_product_to_sale, create_product, update_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True)
ACTION = "flash_sale.headline_replaced"


def _weekday(weekday, hour=10):
    """Un jour de la semaine dans les prochains jours, au moins apres-demain."""
    day = _future_day(3)
    while timezone.localtime(day).weekday() != weekday:
        day += timedelta(days=1)
    return day.replace(hour=hour)


class ReplaceBase(RulesBase):
    def setUp(self):
        super().setUp()
        self.seller.category = "mode"
        self.seller.save()
        self.saturday = _weekday(5)
        self.tuesday = _weekday(1)

    def _headline_sale(self, title, start=None, **extra):
        return self._sale(start=start or self.saturday, title=title, **extra)

    def _title(self, sale):
        sale.refresh_from_db()
        return sale.title

    def _product(self, sale, *, price=8000, promo=None, for_whom=""):
        product = create_product(
            owner=self.seller,
            name="Chemise",
            price=price,
            stock=3,
            characteristics={"type": "Chemise", **({"pour_qui": for_whom} if for_whom else {})},
        )
        link = attach_product_to_sale(flash_sale=sale, product=product, promo_price=promo)
        return product, link

    def _move(self, sale, start):
        with self.captureOnCommitCallbacks(execute=True):
            update_flash_sale(
                sale=sale, seller=self.seller, start_time=start, end_time=start + timedelta(hours=1)
            )


@ON
class ReplaceTests(ReplaceBase):
    def test_date_change(self):
        sale = self._headline_sale("Spécial week-end")
        self._move(sale, self.tuesday)
        new = self._title(sale)
        self.assertNotEqual(new, "Spécial week-end")
        self.assertTrue(SaleHeadline.objects.filter(text=new).exists())
        entry = AuditLog.objects.get(action=ACTION, entity_id=sale.pk)
        self.assertEqual(entry.metadata["old_title"], "Spécial week-end")
        self.assertEqual(entry.metadata["new_title"], new)
        self.assertEqual(
            replacement_notice(sale),
            f"L'accroche « Spécial week-end » n'était plus vraie : remplacée par « {new} ».",
        )

    def test_still_true_headline_is_kept(self):
        sale = self._headline_sale("Spécial week-end")
        self._move(sale, self.saturday + timedelta(days=1))
        self.assertEqual(self._title(sale), "Spécial week-end")
        self.assertFalse(AuditLog.objects.filter(action=ACTION).exists())

    def test_hand_written_title_is_never_replaced(self):
        sale = self._headline_sale("Mes sacs du week-end")
        self._move(sale, self.tuesday)
        with self.captureOnCommitCallbacks(execute=True):
            self._product(sale, for_whom="Homme")
        self.assertEqual(self._title(sale), "Mes sacs du week-end")

    def test_struck_price_removed_by_product_change(self):
        sale = self._headline_sale("Prix en baisse")
        with self.captureOnCommitCallbacks(execute=True):
            product, _ = self._product(sale, price=8000, promo=6000)
        self.assertEqual(self._title(sale), "Prix en baisse")
        with self.captureOnCommitCallbacks(execute=True):
            update_product(product=product, price=6000)
        self.assertNotEqual(self._title(sale), "Prix en baisse")

    def test_product_removed_from_sale(self):
        sale = self._headline_sale("Prix en baisse")
        with self.captureOnCommitCallbacks(execute=True):
            _, link = self._product(sale, price=8000, promo=6000)
        with self.captureOnCommitCallbacks(execute=True):
            link.delete()
        self.assertNotEqual(self._title(sale), "Prix en baisse")

    def test_product_deleted_or_deactivated(self):
        for action in ("delete", "deactivate"):
            sale = self._headline_sale("Prix en baisse", start=self.saturday + timedelta(hours=action == "delete"))
            with self.captureOnCommitCallbacks(execute=True):
                product, _ = self._product(sale, price=8000, promo=6000)
            with self.captureOnCommitCallbacks(execute=True):
                if action == "delete":
                    product.delete()
                else:
                    product.is_active = False
                    product.save(update_fields=["is_active"])
            self.assertNotEqual(self._title(sale), "Prix en baisse", action)

    def test_man_product_removes_a_women_headline(self):
        sale = self._headline_sale("Habille-toi comme une reine")
        with self.captureOnCommitCallbacks(execute=True):
            self._product(sale, for_whom="Homme")
        self.assertNotEqual(self._title(sale), "Habille-toi comme une reine")

    def test_hidden_struck_price_is_false(self):
        sale = self._headline_sale("Prix en baisse")
        self._product(sale, price=8000, promo=6000)
        with override_settings(HAYAFLASH_PROMO_DISPLAY=False):
            self.assertTrue(replace_false_headline(sale.pk))

    def test_early_opening_changes_the_date(self):
        # Horloge figee un mardi a 10 h : ni le jour ni l'heure du test ne comptent.
        now = timezone.make_aware(datetime(2027, 1, 5, 10))
        with patch("django.utils.timezone.now", return_value=now):
            sale = self._headline_sale("Spécial week-end", start=now + timedelta(days=4))  # samedi
            with self.captureOnCommitCallbacks(execute=True):
                sale.open_sale()
            self.assertNotEqual(self._title(sale), "Spécial week-end")

    def test_ended_closed_and_cancelled_sales_do_not_change(self):
        for offset, status in enumerate((FlashSaleStatus.CLOSED, FlashSaleStatus.CANCELLED)):
            sale = self._headline_sale(
                "Spécial week-end", start=self.tuesday + timedelta(hours=offset), status=status
            )
            self.assertFalse(replace_false_headline(sale.pk))
            self.assertEqual(self._title(sale), "Spécial week-end")
        past = self._headline_sale("Spécial week-end", start=timezone.now() - timedelta(days=3))
        self.assertFalse(replace_false_headline(past.pk))

    def test_empty_list_keeps_the_title_unknown(self):
        sale = self._headline_sale("Spécial week-end", start=self.tuesday)
        SaleHeadline.objects.exclude(text="Spécial week-end").delete()
        self.assertTrue(replace_false_headline(sale.pk))
        # Plus aucune accroche possible : un titre du lot B.
        self.assertEqual(self._title(sale), "La mode de mardi matin")

    def test_failure_never_breaks_the_original_save(self):
        sale = self._headline_sale("Spécial week-end")
        with patch(
            "flash_sales.services.headlines.replace_false_headline", side_effect=RuntimeError("panne")
        ):
            with self.assertLogs("flash_sales.services.headlines", level="ERROR"):
                self._move(sale, self.tuesday)
        sale.refresh_from_db()
        self.assertEqual(timezone.localtime(sale.start_time).weekday(), 1)

    def test_no_notice_once_the_title_changed_again(self):
        sale = self._headline_sale("Spécial week-end")
        self._move(sale, self.tuesday)
        sale.refresh_from_db()
        sale.title = "Mon titre"
        sale.save()
        self.assertEqual(replacement_notice(sale), "")


class ReplaceOffTests(ReplaceBase):
    def test_flags_off_nothing_changes(self):
        for flags in (
            {},
            {"HAYAFLASH_HEADLINES": True},
            {"HAYAFLASH_ASSISTED_SALE": True},
        ):
            with self.subTest(flags=flags), override_settings(**flags):
                sale = self._headline_sale(
                    "Spécial week-end", start=self.saturday + timedelta(hours=len(flags))
                )
                self._move(sale, self.tuesday + timedelta(hours=len(flags) * 2))
                self.assertEqual(self._title(sale), "Spécial week-end")
                sale.delete()


@ON
class ReplaceQuickPublishTests(ReplaceBase):
    """La publication rapide peut retirer un prix barre : l'accroche suit."""

    def test_struck_price_removed_by_quick_publish(self):
        sale = self._headline_sale("Prix en baisse")
        with self.captureOnCommitCallbacks(execute=True):
            product, _ = self._product(sale, price=8000, promo=6000)
        self.client.force_login(self.seller.user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("flashsaleproduct-bulk-update", args=[sale.pk]),
                data={"mutations": [{"product_id": product.pk, "promo_price": None}]},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotEqual(self._title(sale), "Prix en baisse")


@ON
class ReplaceAdminTests(AdminBase):
    def test_admin_date_change(self):
        saturday, tuesday = _weekday(5), _weekday(1)
        sale = self._existing(saturday, title="Spécial week-end")
        local = timezone.localtime(tuesday)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.change(  # une heure plus tard, mardi
                sale,
                start_time_0=local.strftime("%Y-%m-%d"),
                start_time_1="10:00:00",
                end_time_0=local.strftime("%Y-%m-%d"),
                end_time_1="11:00:00",
            )
        self.assertEqual(response.status_code, 302, getattr(response, "context", None))
        sale.refresh_from_db()
        self.assertNotEqual(sale.title, "Spécial week-end")
