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
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import SellerProfile, User
from flash_sales.models import FlashSale
from products.models import Product, ProductMedia
from products.services.images import (
    add_product_image,
    delete_product_image,
    reorder_images,
    replace_primary_image,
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

    def test_bulk_upload_by_filename_replaces_only_the_primary(self):
        url = reverse(
            "flashsaleproduct-bulk-upload-images", kwargs={"flash_sale_pk": self.sale.pk}
        )
        response = self.client.post(url, {"files": [photo("Robe.png")]})
        self.assertEqual(response.status_code, 201, response.content)
        self.assert_gallery_kept()
