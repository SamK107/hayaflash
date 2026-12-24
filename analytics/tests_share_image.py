"""Image montree quand le lien d'une vente est partage (F-235)."""
from __future__ import annotations

import re

from django.core.cache import cache

from delivery.tests import DeliveryTestFixture
from products.models import ProductMedia


class ShareImageTests(DeliveryTestFixture):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()

    def _og_image(self) -> str:
        cache.clear()
        html = self.client.get(f"/f/{self.sale.public_slug}/").content.decode()
        return re.search(r'property="og:image" content="([^"]*)"', html).group(1)

    def _add_photo(self) -> None:
        ProductMedia.objects.bulk_create([ProductMedia(product=self.product, file="products/images/photo.jpg")])

    def test_cover_photo_is_shared(self) -> None:
        self._add_photo()
        type(self.sale).objects.filter(pk=self.sale.pk).update(cover_image="flash_sales/covers/affiche.jpg")
        self.assertRegex(self._og_image(), r"^http://.+/media/flash_sales/covers/affiche\.jpg$")

    def test_first_product_photo_when_no_cover(self) -> None:
        self._add_photo()
        self.assertRegex(self._og_image(), r"^http://.+/media/products/images/photo\.jpg$")

    def test_primary_photo_is_shared_not_the_first_added(self) -> None:
        self._add_photo()
        ProductMedia.objects.bulk_create([ProductMedia(
            product=self.product, file="products/images/principale.jpg", is_primary=True, order=5
        )])
        self.assertTrue(self._og_image().endswith("/media/products/images/principale.jpg"))

    def test_default_image_without_any_photo(self) -> None:
        self.assertIn("img/og-default", self._og_image())
