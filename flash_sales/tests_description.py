"""Description d'une vente : repliee quand elle est longue, limitee a 500 caracteres a la saisie."""

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from flash_sales.forms import FlashSaleForm
from flash_sales.models import FlashSale


class DescriptionDisplayTests(SimpleTestCase):
    def html(self, text):
        return render_to_string("partials/_description.html", {"text": text})

    def test_long_or_many_lines_are_folded(self):
        for text in ("a" * 200, "un\ndeux\ntrois\nquatre"):
            self.assertIn("Voir plus", self.html(text))
            self.assertIn("hf-desc--clamp", self.html(text))

    def test_blank_lines_do_not_use_up_the_folded_lines(self):
        html = self.html("Titre\n\n\nSuite " + "x" * 150)
        self.assertNotIn("\n\n", html.split("<p")[1].split("</p>")[0])

    def test_short_text_is_shown_whole(self):
        self.assertNotIn("Voir plus", self.html("Robes en wax."))


class DescriptionLimitTests(SimpleTestCase):
    def errors(self, value, previous=""):
        form = FlashSaleForm(data={"description": value}, instance=FlashSale(description=previous))
        form.is_valid()
        return form.errors.get("description")

    def test_limit_applies_to_new_text(self):
        self.assertIsNone(self.errors("a" * 500))
        self.assertIn("500", self.errors("a" * 501)[0])

    def test_line_breaks_count_once(self):
        self.assertIsNone(self.errors("a\r\n" * 250))

    def test_old_long_text_left_unchanged_is_accepted(self):
        old = "b" * 900
        self.assertIsNone(self.errors(old, previous=old))
        self.assertIsNotNone(self.errors(old + "!", previous=old))
