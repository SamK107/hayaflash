"""F-193 : la Publication rapide mene au catalogue du grossiste."""

from __future__ import annotations

from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from distrib.tests_allocation import Base
from flash_sales.models import FlashSale


@override_settings(DISTRIB_ENABLED=True)
class QuickPublishWholesalerLinkTests(Base):
    def page(self, seller) -> str:
        start = timezone.now() + timedelta(days=1)
        sale = FlashSale.objects.create(owner=seller, title="Vente", start_time=start, end_time=start + timedelta(hours=1))
        self.client.force_login(seller.user)
        return self.client.get(reverse("products:quick_publish", args=[sale.pk])).content.decode()

    def test_attached_seller_gets_a_link_to_the_catalog(self) -> None:
        html = self.page(self.invite.seller)
        self.assertIn(reverse("distrib:reseller_catalog", args=[self.invite.pk]), html)
        self.assertIn(f"Importer depuis {self.d.business_name}", html)

    def test_seller_without_wholesaler_gets_no_link(self) -> None:
        from distrib.tests_models import make_seller

        self.assertNotIn("Importer depuis", self.page(make_seller("+22370000044", "Seule")))

    @override_settings(DISTRIB_ENABLED=False)
    def test_no_link_when_the_module_is_off(self) -> None:
        self.assertNotIn("Importer depuis", self.page(self.invite.seller))
