"""Plusieurs photos par produit : principale, ordre, vue, limite par plan."""

from __future__ import annotations

import importlib
import io
import shutil
import tempfile

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from PIL import Image

from accounts.models import SellerProfile, User
from products.models import Product, ProductMedia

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
