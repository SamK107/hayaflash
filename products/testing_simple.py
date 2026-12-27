"""Base commune des tests « nom de produit sans ecrire » (lot E / D2)."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import SellerProfile
from flash_sales.models import FlashSale, FlashSaleStatus


class SimpleProductBase(TestCase):
    category = "chaussures"

    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user(
            phone="+22300000701", password="x", display_name="Awa"
        )
        self.seller = SellerProfile.objects.create(user=self.user, category=self.category)
        self.sale = self.make_sale()
        self.client.force_login(self.user)

    def make_sale(self, *, live: bool = False, category: str = "", title: str = "Vente"):
        start = timezone.now() + (timedelta(minutes=-5) if live else timedelta(days=1))
        return FlashSale.objects.create(
            owner=self.seller,
            title=title,
            category=category,
            start_time=start,
            end_time=start + timedelta(hours=1),
            status=FlashSaleStatus.LIVE if live else FlashSaleStatus.SCHEDULED,
        )
