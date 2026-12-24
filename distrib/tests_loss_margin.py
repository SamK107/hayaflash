"""F-199 : une marge negative n'est jamais masquee ; elle s'affiche telle quelle, signalee."""

from __future__ import annotations

from decimal import Decimal

from django.urls import reverse

from distrib.models import DistribStatement
from distrib.services import statements
from distrib.tests_money import MONDAY, MoneyBase, aware

FLAG = "Vente à perte"


class LossMarginTests(MoneyBase):
    def make_week(self):
        gain = self.confirmed(aware(2026, 10, 20, 9, 0))  # prix 4800, gros 3000 : +1800
        loss = self.confirmed(aware(2026, 10, 21, 9, 0), promo=2000)  # -1000
        self.assertEqual(loss.reseller_margin, Decimal("-1000"))
        return gain, loss

    def test_the_line_is_negative_and_flagged_in_the_statement(self) -> None:
        self.make_week()
        statements.close_weekly_statements(now=aware(*MONDAY.timetuple()[:5]))
        statement = DistribStatement.objects.get()
        self.assertEqual(statement.amount, Decimal("800"))  # la perte vient en deduction
        self.client.force_login(self.d.user)
        html = self.client.get(reverse("distrib:statement_detail", args=[statement.pk])).content.decode()
        self.assertEqual(html.count(FLAG), 2)  # sur la ligne, et dans le resume du releve
        self.assertIn("-1000 FCFA", html)
        self.assertIn("1800 FCFA", html)

    def test_the_wholesaler_sees_it_on_the_order(self) -> None:
        self.make_week()
        self.client.force_login(self.d.user)
        html = self.client.get(reverse("distrib:orders_fragment")).content.decode()
        self.assertEqual(html.count(FLAG), 1)
        self.assertIn("-1000 FCFA", html)

    def test_the_reseller_sees_it_in_her_gains(self) -> None:
        self.make_week()
        self.client.force_login(self.seller.user)
        html = self.client.get(reverse("distrib:my_gains_fragment")).content.decode()
        self.assertEqual(html.count(FLAG), 1)
        self.assertIn("-1000 FCFA", html)

    def test_a_profitable_sale_is_not_flagged(self) -> None:
        self.confirmed(aware(2026, 10, 20, 9, 0))
        self.client.force_login(self.d.user)
        self.assertNotIn(FLAG, self.client.get(reverse("distrib:orders_fragment")).content.decode())

    def test_a_week_that_ends_negative_makes_no_statement_and_rolls_over(self) -> None:
        loss = self.confirmed(aware(2026, 10, 20, 9, 0), promo=2000)
        self.assertEqual(statements.close_weekly_statements(now=aware(*MONDAY.timetuple()[:5])), 0)
        loss.refresh_from_db()
        self.assertIsNone(loss.statement_id)
        gain = self.confirmed(aware(2026, 10, 27, 9, 0), promo=4800)
        statements.close_weekly_statements(now=aware(2026, 11, 2, 10, 0))
        loss.refresh_from_db()
        gain.refresh_from_db()
        self.assertEqual(loss.statement_id, gain.statement_id)
        self.assertEqual(DistribStatement.objects.get().amount, Decimal("800"))
