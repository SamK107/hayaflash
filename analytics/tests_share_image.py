"""Image montree quand le lien d'une vente est partage (F-235).

WhatsApp n'affiche pas d'apercu pour une image lourde : on partage une copie
JPEG legere, jamais l'original.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import tempfile

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import override_settings
from PIL import Image

from delivery.tests import DeliveryTestFixture
from products.models import ProductMedia

MAX_BYTES = 300_000


def _png(size=(1600, 900), mode="RGB") -> bytes:
    """PNG bruite : volontairement tres lourd, comme une affiche."""
    bands = len(mode)
    img = Image.frombytes(mode, size, os.urandom(size[0] * size[1] * bands))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


class ShareImageTests(DeliveryTestFixture):
    def setUp(self) -> None:
        super().setUp()
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.addCleanup(override.disable)
        cache.clear()

    def _store(self, name: str, content: bytes) -> str:
        return default_storage.save(name, ContentFile(content))

    def _cover(self, content: bytes) -> str:
        name = self._store("flash_sales/covers/affiche.png", content)
        type(self.sale).objects.filter(pk=self.sale.pk).update(cover_image=name)
        return name

    def _photo(self, stem: str, **fields) -> None:
        name = self._store(f"products/images/{stem}.png", _png((600, 600)))
        ProductMedia.objects.bulk_create([ProductMedia(product=self.product, file=name, **fields)])

    def _og_image(self) -> str:
        cache.clear()
        html = self.client.get(f"/f/{self.sale.public_slug}/").content.decode()
        return re.search(r'property="og:image" content="([^"]*)"', html).group(1)

    def _shared_file(self, url: str) -> str:
        return os.path.join(self.media, url.split("/media/", 1)[1])

    def test_heavy_cover_is_shared_as_a_light_jpeg(self) -> None:
        original = _png()
        self.assertGreater(len(original), 2_000_000)
        name = self._cover(original)
        url = self._og_image()
        self.assertRegex(url, r"^http://.+/media/flash_sales/covers/thumbs/share/affiche\.jpg$")
        path = self._shared_file(url)
        self.assertLessEqual(os.path.getsize(path), MAX_BYTES)
        with Image.open(path) as img:
            self.assertEqual(img.format, "JPEG")
            self.assertLessEqual(max(img.size), 1200)
        with default_storage.open(name) as fh:
            self.assertEqual(fh.read(), original)

    def test_transparent_cover_is_accepted(self) -> None:
        self._cover(_png((800, 400), "RGBA"))
        self.assertIn("/thumbs/share/affiche.jpg", self._og_image())

    def test_primary_photo_when_no_cover(self) -> None:
        self._photo("premiere")
        self._photo("principale", is_primary=True, order=5)
        self.assertTrue(self._og_image().endswith("/products/images/thumbs/share/principale.jpg"))

    def test_unreadable_cover_falls_back_to_the_photo(self) -> None:
        self._cover(b"pas une image")
        self._photo("principale")
        self.assertIn("/thumbs/share/principale.jpg", self._og_image())

    def test_default_image_without_any_photo(self) -> None:
        self.assertIn("img/og-default", self._og_image())
