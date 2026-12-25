"""Plusieurs photos par produit : principale, ordre, vue, limite par plan."""

from __future__ import annotations

import importlib
import io
import shutil
import tempfile
from datetime import timedelta

from django.apps import apps
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import SellerProfile, User
from analytics.services.cache import flash_page_version_key, get_page_version
from core.services.thumbnails import thumbnail_name
from flash_sales.models import FlashSale
from products.models import FlashSaleProduct, Product, ProductMedia
from products.services.images import (
    add_product_image,
    delete_product_image,
    reorder_images,
    replace_primary_image,
    set_image_role,
    set_primary_image,
)
from subscriptions.models import Plan, Subscription

MEDIA_ROOT = tempfile.mkdtemp(prefix="hf-multi-images-")


def tearDownModule():
    shutil.rmtree(MEDIA_ROOT, ignore_errors=True)


def photo(name="p.png", size=(40, 40)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ImagesTestCase(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            phone="+22370000901", password="x", display_name="Awa"
        )
        self.seller, _ = SellerProfile.objects.get_or_create(user=user)
        self.product = Product.objects.create(
            owner=self.seller, name="Robe", price=5000, stock_initial=3, stock_available=3
        )

    def media(self, order=0, **kwargs):
        return ProductMedia.objects.create(
            product=self.product, file=photo(), order=order, **kwargs
        )


class PrimaryImageTests(ImagesTestCase):
    def test_no_photo(self):
        self.assertIsNone(self.product.primary_image)

    def test_primary_wins_over_order(self):
        first = self.media(order=0)
        chosen = self.media(order=1, is_primary=True)
        self.assertEqual(self.product.primary_image, chosen)
        self.assertEqual(self.product.images, [chosen, first])

    def test_without_primary_first_by_order(self):
        self.media(order=2)
        first = self.media(order=1)
        self.assertEqual(self.product.primary_image, first)

    def test_database_refuses_two_primaries(self):
        self.media(is_primary=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.media(order=1, is_primary=True)


class DataMigrationTests(ImagesTestCase):
    def test_duplicated_orders_are_renumbered_with_one_primary(self):
        a, b, c = self.media(order=0), self.media(order=0), self.media(order=-1)
        migration = importlib.import_module("products.migrations.0013_reprise_photo_principale")
        migration.forwards(apps, None)
        rows = list(ProductMedia.objects.order_by("order"))
        self.assertEqual([m.pk for m in rows], [c.pk, a.pk, b.pk])
        self.assertEqual([m.order for m in rows], [0, 1, 2])
        self.assertEqual([m.is_primary for m in rows], [True, False, False])


class AddImageTests(ImagesTestCase):
    def add(self, **kwargs):
        return add_product_image(product=self.product, image_file=photo(), **kwargs)

    def test_first_is_primary_then_appended_in_order(self):
        first, second = self.add(), self.add(role="dos")
        self.assertTrue(first.is_primary)
        self.assertFalse(second.is_primary)
        self.assertEqual([first.order, second.order], [0, 1])
        self.assertEqual(second.role, "dos")

    def test_primary_flag_moves(self):
        first, second = self.add(), self.add(primary=True)
        first.refresh_from_db()
        self.assertFalse(first.is_primary)
        self.assertTrue(second.is_primary)

    def test_free_plan_stops_at_three(self):
        for _ in range(3):
            self.add()
        with self.assertRaises(ValidationError):
            self.add()
        self.assertEqual(self.product.media.count(), 3)

    def test_paid_plan_allows_more_and_expiry_deletes_nothing(self):
        sub = Subscription.objects.create(
            seller=self.seller, plan=Plan.PRO, expires_at=timezone.now() + timedelta(days=5)
        )
        for _ in range(5):
            self.add()
        sub.expires_at = timezone.now() - timedelta(days=1)
        sub.save()
        with self.assertRaises(ValidationError):
            self.add()
        self.assertEqual(self.product.media.count(), 5)


class GalleryTests(ImagesTestCase):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = (
            add_product_image(product=self.product, image_file=photo()) for _ in range(3)
        )

    def test_delete_primary_promotes_next_and_removes_file(self):
        name = self.a.file.name
        storage = self.a.file.storage
        with self.captureOnCommitCallbacks(execute=True):
            delete_product_image(self.a)
        self.assertFalse(storage.exists(name))
        self.assertEqual(Product.objects.get(pk=self.product.pk).primary_image, self.b)

    def test_replace_primary_keeps_gallery_even_when_full(self):
        new = replace_primary_image(product=self.product, image_file=photo())
        product = Product.objects.get(pk=self.product.pk)
        self.assertEqual(product.primary_image, new)
        self.assertEqual({m.pk for m in product.images}, {new.pk, self.b.pk, self.c.pk})

    def test_replace_with_invalid_file_keeps_old_photo(self):
        bad = SimpleUploadedFile("x.png", b"pas une image", content_type="image/png")
        with self.assertRaises(ValidationError):
            replace_primary_image(product=self.product, image_file=bad)
        self.assertEqual(self.product.media.count(), 3)

    def test_reorder_and_set_primary(self):
        reorder_images(self.product, [self.c.pk, self.a.pk, self.b.pk])
        set_primary_image(self.b)
        product = Product.objects.get(pk=self.product.pk)
        self.assertEqual([m.pk for m in product.images], [self.b.pk, self.c.pk, self.a.pk])

    def test_reorder_refuses_incomplete_list(self):
        with self.assertRaises(ValidationError):
            reorder_images(self.product, [self.a.pk])


class QuickPublishKeepsGalleryTests(ImagesTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=self.seller,
            title="Vente",
            start_time=now,
            end_time=now + timedelta(hours=2),
        )
        self.main, self.extra = (
            add_product_image(product=self.product, image_file=photo()) for _ in range(2)
        )
        self.client.force_login(self.seller.user)

    def assert_gallery_kept(self):
        product = Product.objects.get(pk=self.product.pk)
        self.assertEqual(len(product.images), 2)
        self.assertNotEqual(product.primary_image.pk, self.main.pk)
        self.assertIn(self.extra.pk, [m.pk for m in product.images])

    def test_assign_image_replaces_only_the_primary(self):
        url = reverse("flashsaleproduct-assign-image", kwargs={"flash_sale_pk": self.sale.pk})
        response = self.client.post(url, {"product_id": self.product.pk, "file": photo()})
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_gallery_kept()


class SellerPhotoScreenTests(ImagesTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=self.seller, title="Vente", start_time=now, end_time=now + timedelta(hours=2)
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product)
        self.client.force_login(self.seller.user)
        self.edit_url = reverse("products:edit", args=[self.sale.pk, self.product.pk])

    def act(self, media, action, **extra):
        url = reverse("products:photo", args=[self.sale.pk, self.product.pk, media.pk])
        return self.client.post(url, {"action": action, **extra})

    def post_product(self, files):
        return self.client.post(
            self.edit_url,
            {
                "name": "Robe",
                "price": 5000,
                "stock_initial": 3,
                "unit": "piece",
                "display_order": 0,
                "image": files,
            },
        )

    def test_several_photos_in_one_submit(self):
        response = self.post_product([photo("a.png"), photo("b.png")])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.product.media.count(), 2)

    def test_photos_over_the_limit_are_refused_with_a_warning(self):
        response = self.post_product([photo(f"{i}.png") for i in range(5)])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.product.media.count(), 3)

    def test_actions(self):
        a, b = (add_product_image(product=self.product, image_file=photo()) for _ in range(2))
        self.assertContains(self.client.get(self.edit_url), "Mettre en principale")
        self.act(b, "primary")
        self.act(b, "up")
        self.act(b, "role", role="dos")
        b.refresh_from_db()
        self.assertEqual((b.is_primary, b.order, b.role), (True, 0, "dos"))
        self.act(b, "delete")
        a.refresh_from_db()
        self.assertTrue(a.is_primary)
        self.assertEqual(self.product.media.count(), 1)

    def test_each_action_confirms_and_stays_on_the_photo_section(self):
        a, b = (add_product_image(product=self.product, image_file=photo()) for _ in range(2))
        expected = {
            "role": "Vue enregistrée : Dos.",
            "primary": "Photo principale mise à jour.",
            "up": "Photo déplacée.",
            "delete": "Photo supprimée.",
        }
        for action, text in expected.items():
            extra = {"role": "dos"} if action == "role" else {}
            response = self.act(b, action, **extra)
            self.assertEqual(response["Location"], self.edit_url + "#photos", action)
            self.assertIn(text, [str(m) for m in get_messages(response.wsgi_request)], action)

    def test_get_is_refused(self):
        a = add_product_image(product=self.product, image_file=photo())
        url = reverse("products:photo", args=[self.sale.pk, self.product.pk, a.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_another_seller_gets_404(self):
        a = add_product_image(product=self.product, image_file=photo())
        other = User.objects.create_user(phone="+22370000902", password="x", display_name="Bina")
        SellerProfile.objects.get_or_create(user=other)
        self.client.force_login(other)
        self.assertEqual(self.act(a, "delete").status_code, 404)
        self.assertEqual(self.product.media.count(), 1)

    def test_forms_carry_a_csrf_token(self):
        add_product_image(product=self.product, image_file=photo())
        html = self.client.get(self.edit_url).content.decode()
        self.assertGreaterEqual(html.count("csrfmiddlewaretoken"), 3)

    def test_suspended_shop_cannot_change_photos(self):
        a = add_product_image(product=self.product, image_file=photo())
        SellerProfile.objects.filter(pk=self.seller.pk).update(is_active=False)
        self.act(a, "delete")
        self.assertEqual(self.product.media.count(), 1)

    def test_public_page_version_changes_with_the_primary_photo(self):
        a, b = (add_product_image(product=self.product, image_file=photo()) for _ in range(2))
        self.sale.refresh_from_db()
        key = flash_page_version_key(self.sale.public_slug)
        before = get_page_version(key)
        set_primary_image(b)
        self.assertGreater(get_page_version(key), before)


class PublicCarouselTests(ImagesTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.sale = FlashSale.objects.create(
            owner=self.seller,
            title="Vente",
            start_time=now - timedelta(minutes=5),
            end_time=now + timedelta(hours=1),
        )
        FlashSaleProduct.objects.create(flash_sale=self.sale, product=self.product)
        self.a, self.b = (
            add_product_image(product=self.product, image_file=photo(size=(1200, 900)))
            for _ in range(2)
        )
        set_primary_image(self.b)
        self.sale.refresh_from_db()

    def test_sale_page_shows_every_photo_primary_first_with_srcset(self):
        html = self.client.get(f"/f/{self.sale.public_slug}/").content.decode()
        self.assertIn("data-hf-carousel", html)
        self.assertLess(html.index(self.b.file.url), html.index(self.a.file.url))
        self.assertIn("200w", html)
        self.assertIn("960w", html)

    def test_deleting_a_photo_removes_its_thumbnails(self):
        self.client.get(f"/f/{self.sale.public_slug}/")
        storage = self.a.file.storage
        thumb = thumbnail_name(self.a.file.name, 960)
        self.assertTrue(storage.exists(thumb))
        with self.captureOnCommitCallbacks(execute=True):
            delete_product_image(self.a)
        self.assertFalse(storage.exists(thumb))


class ViewerMarkupTests(PublicCarouselTests):
    """Ce que static/js/hf-gallery.js attend des pages."""

    def order_page(self):
        url = f"/order/?flash_sale_id={self.sale.pk}&product_id={self.product.pk}"
        return self.client.get(url).content.decode()

    def test_images_carry_viewer_sources_and_view_in_alt(self):
        set_image_role(self.a, "dos")
        html = self.client.get(f"/f/{self.sale.public_slug}/").content.decode()
        for attribute in ("data-hf-gallery", "data-large=", "data-thumb=", "data-full=", 'data-view="Dos"'):
            self.assertIn(attribute, html)
        self.assertIn("Robe - Dos - photo 2 sur 2", html)
        self.assertIn("js/hf-gallery", html)

    def test_order_page_state_open(self):
        html = self.order_page()
        self.assertIn('data-hf-order-cta="order"', html)
        self.assertIn("data-hf-order-form", html)
        self.assertRegex(html, r"data-label='Commander · 5\s?000 FCFA'")

    def test_order_page_state_sold_out(self):
        Product.objects.filter(pk=self.product.pk).update(stock_available=0)
        self.assertIn('data-hf-order-cta="soldout"', self.order_page())

    def test_order_page_state_ended(self):
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=timezone.now() - timedelta(hours=3),
            end_time=timezone.now() - timedelta(hours=1),
        )
        self.assertIn('data-hf-order-cta="ended"', self.order_page())

    def test_order_page_state_not_open_yet(self):
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=timezone.now() + timedelta(hours=1),
            end_time=timezone.now() + timedelta(hours=3),
            status="scheduled",
        )
        self.assertIn('data-hf-order-cta="closed"', self.order_page())
