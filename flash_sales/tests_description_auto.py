"""Description automatique d'une vente : elle suit les produits (spec lot B § 3.3, § 4.2)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.db.models.signals import post_save
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.crud import create_flash_sale
from flash_sales.services.description import build_description, refresh_auto_description
from flash_sales.tests_admin_rules import AdminBase
from flash_sales.tests_rules import RulesBase, _future_day
from products.services.crud import attach_product_to_sale, create_product, update_product

ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)


class DescriptionBase(RulesBase):
    def setUp(self):
        super().setUp()
        self.sale = self._sale(start=_future_day(5).replace(hour=10), description_auto=True)

    def _product(self, price, *, promo=None, stock=5, sale=None, is_active=True, linked=True):
        product = create_product(owner=self.seller, name="Robe", price=price, stock=stock)
        if not is_active:
            product.is_active = False
            product.save()
        link = attach_product_to_sale(
            flash_sale=sale or self.sale, product=product, promo_price=promo, is_active=linked
        )
        return product, link

    def _text(self):
        self.sale.refresh_from_db()
        return self.sale.description


class BuildDescriptionTests(DescriptionBase):
    def test_no_product_is_empty_or_zone_only(self):
        self.assertEqual(build_description(self.sale), "")
        self.sale.delivery_zone = "Kalaban Coura"
        self.assertEqual(build_description(self.sale), "Livraison à Kalaban Coura.")

    def test_sentences(self):
        cases = [
            ([(5000, None)], "1 article à 5 000 F."),
            ([(5000, None), (5000, None)], "2 articles à 5 000 F."),
            ([(5000, None), (7500, None), (12500, None)], "3 articles à partir de 5 000 F."),
            ([(8000, 6000)], "1 article à 6 000 F. En promo."),
            ([(8000, 6000), (9000, 6000)], "2 articles à 6 000 F. Tous en promo."),
            ([(8000, 6000), (9000, None)], "2 articles à partir de 6 000 F. 1 article en promo."),
            (
                [(8000, 6000), (9000, 7000), (9000, None)],
                "3 articles à partir de 6 000 F. 2 articles en promo.",
            ),
            ([(1500000, None)], "1 article à 1 500 000 F."),
        ]
        for prices, expected in cases:
            with self.subTest(expected=expected):
                sale = self._sale(start=_future_day(6))
                for price, promo in prices:
                    self._product(price, promo=promo, sale=sale)
                self.assertEqual(build_description(sale), expected)

    def test_zone_sentence_comes_last_without_double_dot(self):
        self._product(5000)
        self.sale.delivery_zone = "ACI 2000."
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F. Livraison à ACI 2000.")

    def test_inactive_products_not_counted(self):
        self._product(5000)
        self._product(9000, is_active=False)
        self._product(9000, linked=False)
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F.")

    def test_zero_stock_counted(self):
        self._product(5000, stock=0)
        self.assertEqual(build_description(self.sale), "1 article à 5 000 F.")

    def test_no_promo_word_without_struck_price(self):
        self._product(5000)
        self.assertNotIn("promo", build_description(self.sale))
        self._product(8000, promo=6000)
        with override_settings(HAYAFLASH_PROMO_DISPLAY=False):
            self.assertEqual(build_description(self.sale), "2 articles à partir de 5 000 F.")

    def test_max_500_characters(self):
        for i in range(12):
            self._product(1_000_000 + i, promo=900_000 + i)
        self.sale.delivery_zone = "Z" * 200
        self.assertLessEqual(len(build_description(self.sale)), 500)


class RefreshTests(DescriptionBase):
    @ON
    def test_refresh_writes_the_text(self):
        self._product(5000)
        self.assertTrue(refresh_auto_description(self.sale.pk))
        self.assertEqual(self._text(), "1 article à 5 000 F.")
        self.assertFalse(refresh_auto_description(self.sale.pk))  # inchange

    def _assert_noop(self, **changes):
        self._product(5000)
        FlashSale.objects.filter(pk=self.sale.pk).update(description="Mon texte", **changes)
        self.assertFalse(refresh_auto_description(self.sale.pk))
        self.assertEqual(self._text(), "Mon texte")

    @ON
    def test_refresh_noop_manual(self):
        self._assert_noop(description_auto=False)

    @ON
    def test_refresh_noop_closed(self):
        self._assert_noop(status=FlashSaleStatus.CLOSED)

    @ON
    def test_refresh_noop_past_end(self):
        past = timezone.now() - timedelta(days=1)
        self._assert_noop(start_time=past, end_time=past + timedelta(hours=1))

    def test_refresh_noop_switch_off(self):
        self._assert_noop()

    def test_existing_sales_stay_manual(self):
        self.assertFalse(self._sale(start=_future_day(7)).description_auto)


@ON
class FollowsProductsTests(DescriptionBase):
    def _commit(self):
        return self.captureOnCommitCallbacks(execute=True)

    def test_follows_attach_price_change_deactivate_and_delete(self):
        with self._commit():
            first, _ = self._product(5000)
        self.assertEqual(self._text(), "1 article à 5 000 F.")
        with self._commit():
            second, link = self._product(9000)
        self.assertEqual(self._text(), "2 articles à partir de 5 000 F.")
        with self._commit():
            update_product(product=second, price=4000)
        self.assertEqual(self._text(), "2 articles à partir de 4 000 F.")
        with self._commit():
            link.promo_price = 3000
            link.save()
        self.assertEqual(self._text(), "2 articles à partir de 3 000 F. 1 article en promo.")
        with self._commit():
            update_product(product=second, is_active=False)
        self.assertEqual(self._text(), "1 article à 5 000 F.")
        with self._commit():
            update_product(product=second, is_active=True)
        with self._commit():
            link.delete()
        self.assertEqual(self._text(), "1 article à 5 000 F.")
        with self._commit():
            first.delete()
        self.assertEqual(self._text(), "")

    def test_stock_only_save_does_not_recompute(self):
        product, _ = self._product(5000)
        product.stock_available = 2
        with self.captureOnCommitCallbacks() as callbacks:
            product.save(update_fields=["stock_available"])
        self.assertEqual(callbacks, [])

    def test_shared_product_does_not_rewrite_ended_sale(self):
        past = timezone.now() - timedelta(days=2)
        ended = self._sale(
            start=past, status=FlashSaleStatus.COMPLETED, description_auto=True, description="Ancien texte"
        )
        with self._commit():
            product, _ = self._product(5000)
            attach_product_to_sale(flash_sale=ended, product=product)
        with self._commit():
            update_product(product=product, price=6000)
        self.assertEqual(self._text(), "1 article à 6 000 F.")
        ended.refresh_from_db()
        self.assertEqual(ended.description, "Ancien texte")

    def test_refresh_failure_does_not_break_product_save(self):
        with self._commit():
            product, _ = self._product(5000)
        with patch(
            "flash_sales.services.description.build_description", side_effect=RuntimeError("panne")
        ), self.assertLogs("flash_sales.services.description", "ERROR"), self._commit():
            update_product(product=product, price=7000)
        product.refresh_from_db()
        self.assertEqual(product.price, 7000)

    def test_quick_publish_bulk_update_refreshes(self):
        with self._commit():
            resp = self.client.post(
                reverse("flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": self.sale.pk}),
                data={"mutations": [{"product_new": {"name": "Sac", "price": 5000, "stock": 3}}]},
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(self._text(), "1 article à 5 000 F.")

    def test_create_auto_sale_starts_with_zone_sentence(self):
        sale = create_flash_sale(
            owner=self.seller,
            title="Vente",
            start_time=_future_day(8).replace(hour=10),
            end_time=_future_day(8).replace(hour=11),
            delivery_zone="ACI 2000",
            description_auto=True,
        )
        self.assertEqual(sale.description, "Livraison à ACI 2000.")
        self.assertTrue(sale.description_auto)


@ON
class ManualEditTests(DescriptionBase):
    def setUp(self):
        super().setUp()
        with self.captureOnCommitCallbacks(execute=True):
            self._product(5000)
        self.auto_text = "1 article à 5 000 F."

    def _edit(self, description, initial=None, **extra):
        data = {
            "title": "Vente",
            "description": description,
            "description_initial": self.auto_text if initial is None else initial,
            "start_time": timezone.localtime(self.sale.start_time).strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
            "delivery_zone": "",
            **extra,
        }
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse("flash_sales:edit", args=[self.sale.pk]), data)
        self.assertEqual(resp.status_code, 302)
        self.sale.refresh_from_db()

    def test_edit_form_sends_the_text_shown(self):
        resp = self.client.get(reverse("flash_sales:edit", args=[self.sale.pk]))
        self.assertContains(resp, 'name="description_initial" value="1 article à 5 000 F."')

    def test_edit_manual_text_stops_following(self):
        self._edit("Mes robes du soir")
        self.assertFalse(self.sale.description_auto)
        with self.captureOnCommitCallbacks(execute=True):
            self._product(9000)
        self.assertEqual(self._text(), "Mes robes du soir")

    def test_edit_unchanged_stale_text_keeps_auto(self):
        with self.captureOnCommitCallbacks(execute=True):
            self._product(9000)  # ajoute pendant que la page de modification est ouverte
        self._edit(self.auto_text)
        self.assertTrue(self.sale.description_auto)
        self.assertEqual(self.sale.description, "2 articles à partir de 5 000 F.")

    def test_edit_zone_recomputes(self):
        self._edit(self.auto_text, delivery_zone="Kati")
        self.assertEqual(self.sale.description, "1 article à 5 000 F. Livraison à Kati.")

    def test_edit_emptied_returns_to_auto(self):
        self._edit("Mon texte")
        self._edit("", initial="Mon texte")
        self.assertTrue(self.sale.description_auto)
        self.assertEqual(self.sale.description, self.auto_text)

    def test_existing_sale_without_text_stays_manual(self):
        FlashSale.objects.filter(pk=self.sale.pk).update(description="", description_auto=False)
        self._edit("", initial="", title="Nouveau titre")
        self.assertFalse(self.sale.description_auto)
        self.assertEqual(self.sale.description, "")

    def test_switch_off_manual_text_still_stops_following(self):
        with override_settings(HAYAFLASH_ASSISTED_SALE=False):
            self._edit("Mon texte")
        self.assertFalse(self.sale.description_auto)


@ON
class AdminDescriptionTests(AdminBase):
    def setUp(self):
        super().setUp()
        self.sale = self._existing(
            _future_day(5).replace(hour=10), description_auto=True, description="1 article à 5 000 F."
        )

    def _change(self, **overrides):
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.change(self.sale, **{"description": "1 article à 5 000 F.", **overrides})
        self.assertEqual(resp.status_code, 302)
        self.sale.refresh_from_db()

    def test_admin_description_change_stops_following(self):
        self._change(description="Texte de l'équipe")
        self.assertFalse(self.sale.description_auto)

    def test_admin_zone_change_recomputes(self):
        self._change(delivery_zone="Kati")
        self.assertTrue(self.sale.description_auto)
        self.assertEqual(self.sale.description, "Livraison à Kati.")


@ON
class RefreshLockTests(DescriptionBase):
    def test_sale_is_locked_and_cache_signal_kept(self):
        self._product(5000)
        saved = []

        def receiver(sender, instance, **kwargs):
            saved.append(instance.pk)

        post_save.connect(receiver, sender=FlashSale)
        self.addCleanup(post_save.disconnect, receiver, sender=FlashSale)
        manager = FlashSale.objects
        with patch.object(manager, "select_for_update", wraps=manager.select_for_update) as lock:
            self.assertTrue(refresh_auto_description(self.sale.pk))
        lock.assert_called_once_with()
        self.assertEqual(saved, [self.sale.pk])

    def test_text_written_just_before_the_lock_is_kept(self):
        self._product(5000)
        manager = FlashSale.objects
        real = manager.select_for_update

        def manual_edit_then_lock():
            manager.filter(pk=self.sale.pk).update(description="Mon texte", description_auto=False)
            return real()

        with patch.object(manager, "select_for_update", side_effect=manual_edit_then_lock):
            self.assertFalse(refresh_auto_description(self.sale.pk))
        self.assertEqual(self._text(), "Mon texte")
