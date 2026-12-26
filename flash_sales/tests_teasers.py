"""Les apercus (teasers) saisis par le vendeur sont enregistres (lot B, T1)."""

from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from flash_sales.models import FlashSale
from flash_sales.tests_rules import RulesBase, _future_day


class TeaserTests(RulesBase):
    def _post_data(self, **extra):
        start = timezone.localtime(_future_day(3)).replace(hour=10)
        data = {
            "title": "Vente avec apercus",
            "description": "",
            "teasers": "8 sacs de luxe\n5 parfums",
            "start_time": start.strftime("%Y-%m-%dT%H:%M"),
            "duration_preset": "60",
            "delivery_zone": "",
            "category": "",
            "max_orders": "",
        }
        data.update(extra)
        return data

    def test_create_view_saves_teasers(self):
        resp = self.client.post(reverse("flash_sales:create"), self._post_data())
        self.assertEqual(resp.status_code, 302)
        sale = FlashSale.objects.get(owner=self.seller)
        self.assertEqual(sale.teasers.splitlines(), ["8 sacs de luxe", "5 parfums"])

    def test_edit_view_updates_teasers(self):
        sale = self._sale(start=_future_day(3).replace(hour=10), teasers="Ancien")
        url = reverse("flash_sales:edit", args=[sale.pk])
        self.client.post(url, self._post_data(teasers="Nouveau"))
        sale.refresh_from_db()
        self.assertEqual(sale.teasers, "Nouveau")
        self.client.post(url, self._post_data(teasers=""))
        sale.refresh_from_db()
        self.assertEqual(sale.teasers, "")
