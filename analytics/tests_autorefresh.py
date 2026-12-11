"""F-184 : la boutique publique et le detail vendeur savent quand leur etat va changer."""

from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from distrib.tests_models import make_seller
from flash_sales.models import FlashSale, FlashSaleStatus

MARK = "data-hf-autorefresh"


def ms(moment) -> str:
    return str(int(moment.timestamp() * 1000))


class AutoRefreshMarkTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.seller = make_seller("+22370000001")
        self.start = timezone.now() + timedelta(minutes=10)
        self.sale = FlashSale.objects.create(
            owner=self.seller, title="Arrivage", status=FlashSaleStatus.SCHEDULED,
            start_time=self.start, end_time=self.start + timedelta(hours=1),
        )

    def move(self, start_in: int, end_in: int) -> None:
        now = timezone.now()
        FlashSale.objects.filter(pk=self.sale.pk).update(
            start_time=now + timedelta(minutes=start_in), end_time=now + timedelta(minutes=end_in)
        )
        cache.clear()

    def shop(self):
        return self.client.get(reverse("public_seller", kwargs={"slug": self.seller.public_slug}))

    def detail(self):
        self.client.force_login(self.seller.user)
        return self.client.get(reverse("flash_sales:detail", args=[self.sale.pk]))

    def test_public_shop_announces_the_opening_then_the_closing(self) -> None:
        resp = self.shop()
        self.assertContains(resp, MARK)
        self.assertContains(resp, f'data-times="{ms(self.start)}"')
        self.assertContains(resp, f'data-signature="L;U{self.sale.pk}"')
        self.assertContains(resp, "js/hf-autorefresh")
        self.move(-1, 60)
        resp = self.shop()
        self.assertContains(resp, f'data-signature="L{self.sale.pk};U"')
        self.assertContains(resp, f'data-times="{ms(FlashSale.objects.get(pk=self.sale.pk).end_time)}"')

    def test_seller_detail_follows_the_sale_state(self) -> None:
        resp = self.detail()
        self.assertContains(resp, 'data-signature="upcoming"')
        self.assertContains(resp, f'data-times="{ms(self.start)},{ms(self.start + timedelta(hours=1))}"')
        self.move(-1, 60)
        self.assertContains(self.detail(), 'data-signature="live"')

    def test_nothing_to_watch_once_the_sale_is_over(self) -> None:
        self.move(-120, -60)
        self.assertNotContains(self.shop(), MARK)
        self.assertNotContains(self.detail(), MARK)
