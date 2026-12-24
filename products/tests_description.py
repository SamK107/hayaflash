from django.test import SimpleTestCase
from django.template.loader import get_template

from .forms import DESCRIPTION_MAX_LENGTH, ProductForm
from .models import Product


class ProductDescriptionLimitTests(SimpleTestCase):
    def _errors(self, value, previous=""):
        form = ProductForm(
            data={"name": "Sac", "description": value, "price": 5000, "stock_initial": 1,
                  "unit": "piece", "display_order": 0},
            instance=Product(description=previous),
        )
        form._post_clean = lambda: None
        return form.errors.get("description")

    def test_limit_is_500_characters(self):
        self.assertIsNone(self._errors("a" * DESCRIPTION_MAX_LENGTH))
        self.assertTrue(self._errors("a" * (DESCRIPTION_MAX_LENGTH + 1)))

    def test_older_long_description_left_unchanged_is_accepted(self):
        self.assertIsNone(self._errors("a" * 900, previous="a" * 900))

    def test_public_pages_fold_the_product_description(self):
        for name in ("analytics/flash_sale_public.html", "orders/client_order.html"):
            source = get_template(name).template.source
            self.assertIn('with text=p', source)
