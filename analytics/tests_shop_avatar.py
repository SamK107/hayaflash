"""Page boutique : photo de la boutique, sinon ses initiales."""

from __future__ import annotations

from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse

from accounts.models import SellerProfile
from analytics.services.public_pages import _initials
from analytics.tests import ViralGrowthFixture


class InitialsTests(SimpleTestCase):
    def test_two_first_words(self):
        self.assertEqual(_initials("BAMBA DIXER"), "BD")
        self.assertEqual(_initials("Awa"), "A")
        self.assertEqual(_initials("+22370000000"), "")


class ShopAvatarTests(ViralGrowthFixture):
    def _page(self):
        cache.clear()
        return self.client.get(reverse("public_seller", args=[self.seller.public_slug]))

    def test_initials_then_photo(self):
        self.assertContains(self._page(), "shop-initials")
        SellerProfile.objects.filter(pk=self.seller.pk).update(avatar="sellers/avatars/a.jpg")
        page = self._page()
        self.assertContains(page, "shop-avatar")
        self.assertNotContains(page, "shop-initials")
