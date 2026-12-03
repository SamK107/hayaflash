"""C13 : apres « Fermer la vente », une autre vente peut etre ouverte sans attendre l'ancienne fin."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.urls import reverse

from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.rules import MAX_DAILY_SALES
from flash_sales.tests_overlap import OverlapBase


class CloseFreesSlotTests(OverlapBase):
    def setUp(self):
        super().setUp()
        # Vente existante 10h00 -> 11h30, fermee par la vendeuse a 10h20 et 30 s.
        self.closed_at = self.t10 + timedelta(minutes=20, seconds=30)
        self.minute = self.t10 + timedelta(minutes=20)

    def close(self):
        FlashSale.objects.filter(pk=self.existing.pk).update(status=FlashSaleStatus.LIVE)
        self.existing.refresh_from_db()
        with mock.patch("django.utils.timezone.now", return_value=self.closed_at):
            self.existing.close_sale()
        self.existing.refresh_from_db()

    def test_close_records_the_time_and_keeps_the_planned_end(self):
        planned = self.existing.end_time
        self.close()
        self.assertEqual(self.existing.closed_at, self.closed_at)
        self.assertEqual(self.existing.end_time, planned)

    def test_slot_is_free_from_the_minute_of_closing(self):
        self.close()
        self._create(self.minute)

    def test_slot_before_closing_stays_taken(self):
        self.close()
        self.assertOverlapRefused(lambda: self._create(self.t10 + timedelta(minutes=10)))

    def test_slot_stays_taken_while_the_sale_is_open(self):
        self.assertOverlapRefused(lambda: self._create(self.minute))

    def test_slot_stays_free_when_processing_continues(self):
        self.close()
        for status in (FlashSaleStatus.EXECUTING, FlashSaleStatus.COMPLETED):
            self.existing.status = status
            self.existing.save(update_fields=["status"])
            sale = self._create(self.t10 + timedelta(minutes=30), hours=0.5)
            sale.delete()

    def test_scheduled_sale_can_be_opened_right_after_closing(self):
        later = self._sale(start=self.t10 + timedelta(hours=3), hours=1, title="Suivante")
        self.close()
        with mock.patch("django.utils.timezone.now", return_value=self.closed_at + timedelta(seconds=5)):
            later.open_sale()
        self.assertEqual(later.status, FlashSaleStatus.LIVE)

    def test_daily_limit_still_counts_closed_sales(self):
        self.close()
        for index in range(1, MAX_DAILY_SALES):
            self._create(self.t10 + timedelta(hours=2 * index))
        with self.assertRaises(Exception) as cm:
            self._create(self.t10 + timedelta(hours=2 * MAX_DAILY_SALES))
        self.assertIn("ventes ce jour-là", " ".join(cm.exception.messages))

    def test_close_button_records_the_time(self):
        FlashSale.objects.filter(pk=self.existing.pk).update(status=FlashSaleStatus.LIVE)
        self.client.force_login(self.seller.user, backend="django.contrib.auth.backends.ModelBackend")
        self.client.post(reverse("flash_sales:close", args=[self.existing.pk]))
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.status, FlashSaleStatus.CLOSED)
        self.assertIsNotNone(self.existing.closed_at)

    def test_sale_reopened_by_hand_takes_its_slot_again(self):
        self.close()
        FlashSale.objects.filter(pk=self.existing.pk).update(status=FlashSaleStatus.LIVE)
        self.assertOverlapRefused(lambda: self._create(self.minute))
