"""Lot E / D2 : nom compose sans ecrire et ecran « Nouveau produit » simple."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import SellerProfile
from accounts.services.suspension import suspend_shop
from products.models import FlashSaleProduct, Product, StockMovement
from products.services.crud import create_product
from products.services.naming import compose_product, propose_product_name, screen_catalog
from products.testing_simple import SimpleProductBase

ON = override_settings(HAYAFLASH_SIMPLE_PRODUCT=True)


class ComposeTests(SimpleProductBase):
    def compose(self, family="chaussures", name="", description="", **choices):
        choices = {"family": family, **choices}
        return compose_product(
            seller=self.seller, choices=choices,
            name=name, description=description,
        )

    def test_name_without_agreement(self):
        data = self.compose(type="Chaussures", for_whom="Femme", color="Noir")
        self.assertEqual(data["name"], "Chaussures femme · Noir")

    def test_brand_only_if_chosen_and_nothing_added(self):
        self.assertEqual(self.compose(type="Baskets")["name"], "Baskets")
        data = self.compose(type="Baskets", for_whom="Homme", brand="Nike", color="Blanc")
        self.assertEqual(data["name"], "Baskets homme Nike · Blanc")
        for word in ("original", "authentique"):
            self.assertNotIn(word, (data["name"] + data["description"]).lower())

    def test_other_brand_written(self):
        data = self.compose(type="Sandales", brand="  Bata  ")
        self.assertEqual(data["name"], "Sandales Bata")
        self.assertEqual(data["characteristics"]["marque"], "Bata")

    def test_details_go_to_empty_description(self):
        data = self.compose(type="Chaussures", sizes=["40", "38", "39"], state="Neuf")
        self.assertEqual(data["description"], "Taille : 38, 39, 40 · Neuf")
        self.assertEqual(
            data["characteristics"],
            {"famille": "chaussures", "type": "Chaussures", "tailles": ["38", "39", "40"],
             "etat": "Neuf"},
        )

    def test_written_description_is_kept(self):
        data = self.compose(type="Chaussures", state="Occasion", description="Tres jolies")
        self.assertEqual(data["description"], "Tres jolies")

    def test_state_never_assumed(self):
        data = self.compose(type="Chaussures")
        self.assertEqual(data["description"], "")
        self.assertNotIn("etat", data["characteristics"])

    def test_written_name_never_replaced(self):
        data = self.compose(type="Chaussures", color="Noir", name="  Mes belles  ")
        self.assertEqual(data["name"], "Mes belles")

    def test_type_or_written_name_required(self):
        with self.assertRaisesMessage(ValidationError, "Choisis le type d'article."):
            self.compose(color="Noir")
        self.assertEqual(self.compose(name="Truc")["name"], "Truc")

    def test_other_type_gives_article_n(self):
        self.assertEqual(self.compose(type="Autre")["name"], "Article 1")
        self.assertEqual(self.compose(type="Autre", color="Noir")["name"], "Article 1 · Noir")

    def test_article_n_counts_own_shop_only(self):
        other = SellerProfile.objects.create(
            user=type(self.user).objects.create_user(
                phone="+22300000702", password="x", display_name="B"
            )
        )
        create_product(owner=other, name="X", price=100, stock=1)
        self.assertEqual(propose_product_name(self.seller), "Article 1")
        create_product(owner=self.seller, name="Y", price=100, stock=1)
        self.assertEqual(propose_product_name(self.seller), "Article 2")

    def test_values_outside_lists_are_refused(self):
        bad = (
            {"type": "Robe"},  # pas un type de la famille Chaussures
            {"family": "vehicules"},
            {"type": "Chaussures", "color": "Turquoise"},
            {"type": "Chaussures", "colors": ["Noir", "Turquoise"]},
            {"type": "Chaussures", "for_whom": "Bebe"},
            {"type": "Chaussures", "sizes": ["99"]},
            {"type": "Chaussures", "state": "Comme neuf"},
            {"type": "Chaussures", "brand": "x" * 41},
            {"type": ["Chaussures"]},
        )
        for choices in bad:
            with self.subTest(choices=choices), self.assertRaises(ValidationError):
                self.compose(**choices)

    def test_size_lists_follow_type_and_person(self):
        ok = (
            ("mode", {"type": "Robe", "sizes": ["XS", "3XL"]}),
            ("mode", {"type": "Jean", "sizes": ["28", "44"]}),
            ("mode", {"type": "Robe", "for_whom": "Enfant", "sizes": ["2 ans", "14 ans"]}),
            ("chaussures", {"type": "Babouches", "sizes": ["36", "46"]}),
            ("chaussures", {"type": "Baskets", "for_whom": "Enfant", "sizes": ["20", "35"]}),
            ("parfums", {"type": "Parfum", "sizes": ["3 ml", "6 ml", "12 ml", "100 ml"]}),
        )
        for family, choices in ok:
            with self.subTest(choices=choices):
                self.compose(family, **choices)
        refused = (
            ("mode", {"type": "Pagne", "sizes": ["M"]}),
            ("mode", {"type": "Voile/Hijab", "sizes": ["M"]}),
            ("mode", {"type": "Pantalon", "sizes": ["M"]}),
            ("parfums", {"type": "Encens (wusulan)", "sizes": ["3 ml"]}),
            ("beaute", {"type": "Savon", "sizes": ["50 ml"]}),
            ("chaussures", {"type": "Baskets", "for_whom": "Enfant", "sizes": ["46"]}),
        )
        for family, choices in refused:
            with self.subTest(choices=choices), self.assertRaises(ValidationError):
                self.compose(family, **choices)


@ON
class SimpleScreenTests(SimpleProductBase):
    def url(self, sale=None):
        return reverse("products:create", args=[(sale or self.sale).pk])

    def post(self, sale=None, **data):
        payload = {"price": "5000", "stock_initial": "1", "family": "chaussures"}
        payload.update(data)
        return self.client.post(self.url(sale), payload)

    def test_field_order_and_more_options(self):
        html = self.client.get(self.url()).content.decode()
        order = [
            'name="image"', 'name="family"', 'name="article_type"', 'name="for_whom"', 'name="colors"',
            'name="sizes"', 'name="price"', 'name="stock_initial"', "Plus d'options",
            'name="state"', 'name="brand"', 'name="name"', 'name="description"',
            'name="unit"', 'name="display_order"',
        ]
        start = html.index("<form")  # la page porte aussi <meta name="description">
        positions = [html.index(marker, start) for marker in order]
        self.assertEqual(positions, sorted(positions))
        for text in ("Enlever 1", "Ajouter 1", "Ajouter le produit", "Prix (FCFA)", "Quantité"):
            self.assertIn(text, html)
        # Seule la famille (celle du type de la vente) est preselectionnee.
        self.assertEqual(html.count(" checked"), 1)
        self.assertRegex(html, r'value="chaussures"[^>]*checked')
        self.assertNotRegex(html, r"\son[a-z]+=")
        self.assertRegex(html, r'name="stock_initial"[^>]*value="1"')

    def test_every_family_offered_whatever_the_sale(self):
        for category, selected in (("maison", "maison"), ("autre", "")):
            sale = self.make_sale(category=category, title=category)
            self.seller.category = ""
            self.seller.save()
            html = self.client.get(self.url(sale)).content.decode()
            self.assertIn('value="Marmite"', html)
            self.assertIn('value="Sandales"', html)
            self.assertEqual(screen_catalog(self.seller, category)["selected"], selected)

    def test_post_minimal_creates_and_attaches_product(self):
        response = self.post(
            article_type="Chaussures", for_whom="Femme", colors="Noir"
        )
        self.assertRedirects(response, reverse("flash_sales:detail", args=[self.sale.pk]))
        product = Product.objects.get()
        self.assertEqual(product.name, "Chaussures femme · Noir")
        self.assertEqual((product.price, product.stock_available), (Decimal("5000"), 1))
        self.assertEqual((product.unit, product.display_order), ("piece", 0))
        self.assertIsNone(FlashSaleProduct.objects.get().promo_price)
        self.assertEqual(
            StockMovement.objects.get().movement_type, StockMovement.MovementType.INITIAL
        )
        self.assertEqual(
            product.characteristics,
            {"famille": "chaussures", "type": "Chaussures", "pour_qui": "Femme",
             "couleurs": ["Noir"]},
        )

    def test_details_and_options_saved(self):
        self.post(
            article_type="Baskets", sizes=["38", "39", "40"], state="Neuf", brand="Puma",
            unit="paire", display_order="3",
        )
        product = Product.objects.get()
        self.assertEqual(product.name, "Baskets Puma")
        self.assertEqual(product.description, "Taille : 38, 39, 40 · Neuf")
        self.assertEqual((product.unit, product.display_order), ("paire", 3))
        self.assertEqual(product.characteristics["marque"], "Puma")

    def test_written_name_wins(self):
        self.post(article_type="Autre", name="Sac de ma soeur", color="Noir")
        self.assertEqual(Product.objects.get().name, "Sac de ma soeur")

    def test_type_and_price_required(self):
        response = self.post()
        self.assertContains(response, "Choisis le type d")
        response = self.post(article_type="Chaussures", price="")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Product.objects.count(), 0)

    def test_value_outside_list_refused(self):
        for extra in ({"article_type": "Robe"}, {"article_type": "Chaussures", "sizes": ["99"]}):
            response = self.post(**extra)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(Product.objects.count(), 0)

    def test_choices_kept_after_error(self):
        html = self.post(
            article_type="Chaussures", colors=["Rouge", "Noir"],
            sizes=["41"], price=""
        ).content.decode()
        self.assertRegex(html, r'value="Chaussures"[^>]*checked')
        self.assertRegex(html, r'value="Rouge"[^>]*checked')
        self.assertRegex(html, r'value="Noir"[^>]*checked')
        self.assertRegex(html, r'value="41"[^>]*checked')

    def test_more_options_opens_on_error(self):
        closed = self.client.get(self.url()).content.decode()
        self.assertIn('data-more="0"', closed)
        opened = self.post(article_type="Chaussures", display_order="abc").content.decode()
        self.assertIn('data-more="1"', opened)

    def test_more_options_opens_when_needed_after_error(self):
        opened = (
            {"article_type": "Autre"},  # « Autre » sans nom : le champ Nom est attendu
            {"article_type": "Chaussures", "description": "Tres jolies"},
            {"article_type": "Chaussures", "unit": "paire"},
            {"article_type": "Chaussures", "display_order": "3"},
            {"article_type": "Chaussures", "name": "Mes belles"},
            {"article_type": "Chaussures", "state": "Neuf"},
        )
        for extra in opened:
            with self.subTest(extra=extra):
                html = self.post(price="", **extra).content.decode()
                self.assertIn('data-more="1"', html)
        closed = self.post(
            price="", article_type="Chaussures", unit="piece", display_order="0"
        ).content.decode()
        self.assertIn('data-more="0"', closed)

    def test_edit_screen_unchanged(self):
        self.post(article_type="Chaussures")
        product = Product.objects.get()
        html = self.client.get(
            reverse("products:edit", args=[self.sale.pk, product.pk])
        ).content.decode()
        self.assertNotIn('name="article_type"', html)
        self.assertIn('name="name"', html)

    def test_suspended_shop_cannot_create(self):
        suspend_shop(self.seller, actor=None, reason="Test")
        response = self.post(article_type="Chaussures")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Product.objects.count(), 0)

    def test_finished_sale_stays_locked(self):
        sale = self.make_sale(title="Finie")
        sale.status = "completed"
        sale.start_time = timezone.now() - timedelta(days=2)
        sale.end_time = sale.start_time + timedelta(hours=1)
        sale.save(update_fields=["status", "start_time", "end_time"])
        self.post(sale, article_type="Chaussures")
        self.assertEqual(Product.objects.count(), 0)


class SwitchOffTests(SimpleProductBase):
    def test_off_by_default(self):
        from django.conf import settings

        self.assertFalse(getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False))

    def test_classic_screen_and_behaviour(self):
        url = reverse("products:create", args=[self.sale.pk])
        html = self.client.get(url).content.decode()
        for marker in ('name="article_type"', "Plus d'options", "hf-simple"):
            self.assertNotIn(marker, html)
        self.assertLess(html.index('name="name"'), html.index('name="price"'))
        # Le nom reste obligatoire, les choix sont ignores.
        response = self.client.post(
            url, {"price": "5000", "stock_initial": "2", "unit": "piece",
                  "display_order": "0", "article_type": "Chaussures"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Product.objects.count(), 0)
