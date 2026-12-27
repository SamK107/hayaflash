"""Corrections du 27/12 (LOT_E_SPEC § Corrections) : familles, couleurs, marque,
suppression, double envoi, prix vide, vignettes de la boutique."""

from __future__ import annotations

import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from core.models import AuditLog
from core.services.thumbnails import THUMB_SMALL, get_thumbnail
from flash_sales.services.product_line import product_line
from products.catalog_defaults import ICONS
from products.models import FlashSaleProduct, Product, ProductFamily, ProductType
from products.services.crud import add_product_image, attach_product_to_sale, create_product
from products.services.naming import (
    colors_of,
    compose_product,
    default_families,
    load_families,
    screen_catalog,
)
from products.testing_simple import SimpleProductBase

ON = override_settings(HAYAFLASH_SIMPLE_PRODUCT=True)

EXPECTED = {
    "Mode": "Robe, Boubou, Chemise, T-shirt, Pantalon, Jupe, Ensemble, Pagne, Foulard, Bazin, "
    "Tissu, Voile/Hijab, Abaya, Jean, Sous-vêtements",
    "Chaussures": "Chaussures, Sandales, Baskets, Talons, Bottes, Babouches, Claquettes, Mocassins",
    "Sacs": "Sac à main, Sac à dos, Pochette, Portefeuille, Valise",
    "Beauté": "Crème, Savon, Huile de beauté, Maquillage, Perruque, Mèches, Déodorant",
    "Parfums": "Parfum, Brume, Encens (wusulan)",
    "Montres et bijoux": "Montre, Collier, Bracelet, Bague, Boucles d'oreilles, Parure",
    "Chapeaux": "Chapeau, Casquette, Bonnet",
    "Électronique": "Téléphone, Écouteurs, Chargeur, Télévision, Ventilateur, Enceinte, "
    "Montre connectée, Batterie externe",
    "Alimentation et boissons": "Riz, Huile alimentaire, Sucre, Lait, Jus, Boisson, Épices, Thé",
    "Maison": "Drap, Rideau, Tapis, Marmite, Vaisselle, Lampe",
    "Autre": "",
}


def _photo(name="p.jpg"):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(buffer, "JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _named(families):
    return {f["name"]: ", ".join(t["name"] for t in f["types"][:-1]) for f in families}


class CatalogTests(SimpleProductBase):
    def test_seeded_table_and_code_fallback_match_the_validated_list(self):
        self.assertEqual(ProductFamily.objects.count(), 11)
        self.assertEqual(_named(load_families()), EXPECTED)
        self.assertEqual(load_families(), default_families())
        for family in load_families():
            self.assertEqual(family["types"][-1]["code"], "Autre")

    def test_data_migration_is_reversible_and_keeps_admin_rows(self):
        from importlib import import_module

        from django.apps import apps

        seed = import_module("products.migrations.0015_seed_catalog")
        ProductFamily.objects.create(name="Jouets")
        seed.unseed(apps, None)
        self.assertEqual([f.code for f in ProductFamily.objects.all()], ["jouets"])
        self.assertFalse(ProductType.objects.exists())
        seed.seed(apps, None)  # la famille de l'admin reste, les autres reviennent
        self.assertEqual(ProductFamily.objects.count(), 12)
        self.assertEqual([f for f in load_families() if f["code"] != "jouets"], default_families())

    def test_seed_keeps_admin_settings(self):
        from importlib import import_module

        from django.apps import apps

        seed = import_module("products.migrations.0015_seed_catalog")
        ProductFamily.objects.filter(code="mode").update(name="Habits", is_active=False)
        ProductType.objects.filter(code="Robe").update(plural="Jolies robes")
        ProductFamily.objects.filter(code="sacs").delete()
        seed.seed(apps, None)
        mode = ProductFamily.objects.get(code="mode")
        self.assertEqual((mode.name, mode.is_active), ("Habits", False))
        self.assertEqual(ProductType.objects.get(code="Robe").plural, "Jolies robes")
        self.assertEqual(ProductFamily.objects.get(code="sacs").types.count(), 5)

    def test_for_whom_and_colors_follow_the_type(self):
        families = {f["code"]: f for f in load_families()}

        def flags(family, code):
            row = next(t for t in families[family]["types"] if t["code"] == code)
            return row["for_whom"], row["colors"]

        self.assertEqual(flags("beaute", "Savon"), (False, False))
        self.assertEqual(flags("beaute", "Perruque"), (False, True))
        self.assertEqual(flags("parfums", "Parfum"), (True, False))
        self.assertEqual(flags("parfums", "Encens (wusulan)"), (False, False))
        self.assertEqual(flags("alimentation", "Riz"), (False, False))
        self.assertEqual(flags("maison", "Lampe"), (False, True))
        self.assertEqual(flags("autre", "Autre"), (False, True))

    def test_useless_choices_are_dropped(self):
        data = compose_product(
            seller=self.seller,
            choices={"family": "alimentation", "type": "Riz", "for_whom": "Femme", "colors": ["Noir"]},
        )
        self.assertEqual(data["name"], "Riz")
        self.assertEqual(data["characteristics"], {"famille": "alimentation", "type": "Riz"})

    def test_fallback_when_empty_or_unreadable(self):
        ProductFamily.objects.all().delete()
        self.assertEqual(_named(load_families()), EXPECTED)
        with patch(
            "products.services.naming.ProductFamily.objects.filter",
            side_effect=DatabaseError("illisible"),
        ), self.assertLogs("products.services.naming", level="ERROR"):
            self.assertEqual(_named(load_families()), EXPECTED)

    def test_admin_changes_apply_without_redeploy(self):
        family = ProductFamily.objects.get(code="sacs")
        family.types.filter(code="Valise").update(is_active=False)
        ProductType.objects.create(family=family, name="Cartable", plural="Cartables")
        robe = ProductType.objects.get(code="Robe")
        robe.name, robe.plural = "Robe longue", "Robes longues"
        robe.save()
        ProductFamily.objects.filter(code="chapeaux").update(is_active=False)
        families = {f["code"]: f for f in load_families()}
        self.assertNotIn("chapeaux", families)
        names = [t["name"] for t in families["sacs"]["types"]]
        self.assertEqual(names[-2:], ["Cartable", "Autre"])
        self.assertNotIn("Valise", names)
        data = compose_product(seller=self.seller, choices={"family": "mode", "type": "Robe"})
        self.assertEqual(data["name"], "Robe longue")
        self.assertEqual(data["characteristics"]["type"], "Robe")  # identifiant stable

    def test_new_family_gets_a_code(self):
        family = ProductFamily.objects.create(name="Jouets", icon="package")
        self.assertEqual(family.code, "jouets")
        self.assertEqual(ProductFamily.objects.create(name="Jouets").code, "jouets-2")

    def test_every_icon_is_in_the_vendored_lucide(self):
        from pathlib import Path

        from django.conf import settings

        script = Path(settings.BASE_DIR, "static/vendor/lucide/lucide-0.462.0.min.js").read_text(
            encoding="utf-8"
        )
        for icon in ICONS:
            pascal = "".join(part[:1].upper() + part[1:] for part in icon.split("-"))
            self.assertRegex(script, rf"\b{pascal}[=:]", icon)

    def test_admin_pages(self):
        admin = get_user_model().objects.create_superuser(phone="+22300000798", password="x")
        self.client.force_login(admin)
        family = ProductFamily.objects.get(code="mode")
        for url in (
            reverse("admin:products_productfamily_changelist"),
            reverse("admin:products_productfamily_change", args=[family.pk]),
            reverse("admin:products_productfamily_add"),
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_admin_save_really_changes_the_screens(self):
        admin = get_user_model().objects.create_superuser(phone="+22300000797", password="x")
        self.client.force_login(admin)
        family = ProductFamily.objects.get(code="chapeaux")
        url = reverse("admin:products_productfamily_change", args=[family.pk])
        page = self.client.get(url)
        data = {"name": "Coiffes", "icon": family.icon, "position": family.position,
                "for_whom": "on", "colors": "on", "is_active": "on"}
        for inline in page.context["inline_admin_formsets"]:
            formset = inline.formset
            prefix = formset.prefix
            data.update({
                f"{prefix}-TOTAL_FORMS": str(len(formset.initial_forms) + 1),
                f"{prefix}-INITIAL_FORMS": str(len(formset.initial_forms)),
                f"{prefix}-MIN_NUM_FORMS": "0",
                f"{prefix}-MAX_NUM_FORMS": "1000",
            })
            for form in formset.initial_forms:
                for name in form.fields:
                    value = form[name].value()
                    if value not in (None, False):
                        data[form.add_prefix(name)] = "on" if value is True else value
                data[form.add_prefix("family")] = family.pk
            new = f"{prefix}-{len(formset.initial_forms)}"
            data.update({f"{new}-name": "Turban", f"{new}-plural": "Turbans", f"{new}-position": "40",
                         f"{new}-is_active": "on", f"{new}-family": family.pk})
        self.assertRedirects(self.client.post(url, data),
                             reverse("admin:products_productfamily_changelist"))
        saved = next(f for f in load_families() if f["code"] == "chapeaux")
        self.assertEqual(saved["name"], "Coiffes")
        self.assertEqual([t["name"] for t in saved["types"]],
                         ["Chapeau", "Casquette", "Bonnet", "Turban", "Autre"])

    def test_last_family_of_the_shop_is_preselected(self):
        self.assertEqual(screen_catalog(self.seller, "autre")["selected"], "")
        self.assertEqual(screen_catalog(self.seller, "mode")["selected"], "mode")
        create_product(
            owner=self.seller, name="P", price=100, stock=1, characteristics={"famille": "parfums"}
        )
        create_product(owner=self.seller, name="Ancien", price=100, stock=1)
        self.assertEqual(screen_catalog(self.seller, "mode")["selected"], "parfums")


class ColorAndBrandTests(SimpleProductBase):
    def compose(self, **choices):
        return compose_product(
            seller=self.seller, choices={"family": "chaussures", "type": "Baskets", **choices}
        )

    def test_one_color_stays_in_the_name(self):
        data = self.compose(colors=["Noir"])
        self.assertEqual((data["name"], data["description"]), ("Baskets · Noir", ""))

    def test_several_colors_go_to_the_details(self):
        data = self.compose(colors=["Blanc", "Noir"], state="Neuf")
        self.assertEqual(data["name"], "Baskets")
        self.assertEqual(data["description"], "Couleurs : Noir, Blanc · Neuf")
        self.assertEqual(data["characteristics"]["couleurs"], ["Noir", "Blanc"])

    def test_old_single_string_is_read(self):
        self.assertEqual(self.compose(color="Noir")["name"], "Baskets · Noir")
        self.assertEqual(colors_of({"couleur": "Noir"}), ["Noir"])
        self.assertEqual(colors_of({"couleurs": ["Noir", "Blanc"]}), ["Noir", "Blanc"])
        self.assertEqual(colors_of({}), [])

    def test_brand_is_free_and_nothing_added_when_empty(self):
        data = self.compose(brand="   ")
        self.assertEqual(data["name"], "Baskets")
        self.assertNotIn("marque", data["characteristics"])
        self.assertEqual(self.compose(brand="Xyz")["name"], "Baskets Xyz")


@ON
class ScreenTests(SimpleProductBase):
    def test_no_proposed_brand_and_empty_price(self):
        for url in (
            reverse("products:create", args=[self.sale.pk]),
            reverse("products:quick_publish", args=[self.sale.pk]),
        ):
            html = self.client.get(url).content.decode()
            for brand in ("Nike", "Samsung", "Autre marque"):
                self.assertNotIn(brand, html)
            self.assertIn("Marque (facultatif)", html)
            self.assertNotRegex(html, r"\son[a-z]+=")
        html = self.client.get(reverse("products:create", args=[self.sale.pk])).content.decode()
        price = html[html.index('name="price"') - 80 : html.index('name="price"') + 160]
        self.assertNotIn("value=", price)
        self.assertIn(" data-hf-once", html)

    def test_families_and_types_never_cut_words(self):
        from pathlib import Path

        from django.conf import settings

        css = Path(settings.BASE_DIR, "static/css/hf-simple.css").read_text(encoding="utf-8")
        rule = css[css.index(".hf-simple-words {") :]
        self.assertIn("minmax(7rem, 1fr)", rule[: rule.index("}")])
        self.assertRegex(css, r"\.hf-simple-words [^{]*\{[^}]*overflow-wrap: break-word")
        families = len(load_families())
        for url, count in (
            (reverse("products:create", args=[self.sale.pk]), families + 1),
            (reverse("products:quick_publish", args=[self.sale.pk]), families + 1),
        ):
            html = self.client.get(url).content.decode()
            self.assertEqual(html.count("hf-simple-grid hf-simple-words"), count, url)

    def test_delete_from_the_product_page(self):
        product = create_product(owner=self.seller, name="Doublon", price=5000, stock=1)
        attach_product_to_sale(flash_sale=self.sale, product=product)
        edit = self.client.get(reverse("products:edit", args=[self.sale.pk, product.pk]))
        url = reverse("products:delete", args=[self.sale.pk, product.pk])
        self.assertContains(edit, f'action="{url}"')
        self.assertContains(edit, "data-hf-confirm=")
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url)
        self.assertRedirects(response, reverse("flash_sales:detail", args=[self.sale.pk]))
        self.assertFalse(Product.objects.exists())
        self.assertFalse(FlashSaleProduct.objects.exists())
        self.assertTrue(AuditLog.objects.filter(action="product.delete").exists())

    def order(self, sale, product):
        from orders.services.create_order import create_order

        create_order(
            {
                "flash_sale_id": sale.pk,
                "customer_name": "Fanta",
                "customer_phone": "+22370000001",
                "client_request_id": f"suppression-{sale.pk}-{product.pk}",
                "items": [{"product_id": product.pk, "quantity": 1}],
                "delivery": {"address_text": "ACI, Bamako", "geo_method": "manual"},
            }
        )

    def refused(self, sale, product, message):
        """La fiche n'offre pas la corbeille ; les deux routes refusent avec ce message."""
        page = self.client.get(reverse("products:edit", args=[sale.pk, product.pk]))
        url = reverse("products:delete", args=[sale.pk, product.pk])
        if page.status_code == 200:
            self.assertNotContains(page, f'action="{url}"')
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual([str(m) for m in get_messages(response.wsgi_request)][-1], message)
        api = self.client.post(
            reverse("flashsaleproduct-delete-product", kwargs={"flash_sale_pk": sale.pk}),
            {"product_id": product.pk, "simple": True},
            content_type="application/json",
        )
        self.assertEqual((api.status_code, api.json()["detail"]), (409, message))
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())

    def test_delete_refused(self):
        sale = self.make_sale(live=True, title="Live")
        product = create_product(owner=self.seller, name="P", price=5000, stock=5)
        attach_product_to_sale(flash_sale=sale, product=product)
        self.refused(
            sale, product,
            "Vente en cours : ce produit ne peut pas être supprimé. "
            "Décoche « En vente » dans Publication rapide pour le retirer.",
        )
        self.order(sale, product)
        self.refused(
            sale, product,
            "Vente en cours : ce produit a déjà été commandé, il ne peut pas être retiré.",
        )
        sale.status = "completed"
        sale.save(update_fields=["status"])
        attach_product_to_sale(flash_sale=self.sale, product=product)
        self.refused(
            self.sale, product,
            "Ce produit a déjà des commandes : il ne peut pas être supprimé. "
            "Décoche « En vente » dans Publication rapide pour le retirer de la vente.",
        )

    def test_advanced_grid_keeps_its_messages(self):
        sale = self.make_sale(live=True, title="Live")
        product = create_product(owner=self.seller, name="P", price=5000, stock=5)
        attach_product_to_sale(flash_sale=sale, product=product)
        url = reverse("flashsaleproduct-delete-product", kwargs={"flash_sale_pk": sale.pk})
        response = self.client.post(url, {"product_id": product.pk}, content_type="application/json")
        self.assertIn("Masque-le plutôt", response.json()["detail"])

    def test_delete_refused_for_another_shop_and_suspended_shop(self):
        from accounts.models import SellerProfile
        from accounts.services.suspension import suspend_shop

        product = create_product(owner=self.seller, name="P", price=5000, stock=1)
        attach_product_to_sale(flash_sale=self.sale, product=product)
        url = reverse("products:delete", args=[self.sale.pk, product.pk])
        intruder = get_user_model().objects.create_user(
            phone="+22300000703", password="x", display_name="B"
        )
        SellerProfile.objects.create(user=intruder)
        self.client.force_login(intruder)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.user)
        suspend_shop(self.seller, actor=None, reason="Test")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(Product.objects.exists())


class SwitchOffTests(SimpleProductBase):
    def test_nothing_new_when_off(self):
        product = create_product(owner=self.seller, name="P", price=5000, stock=1)
        add_product_image(product=product, image_file=_photo())
        attach_product_to_sale(flash_sale=self.sale, product=product)
        url = reverse("products:delete", args=[self.sale.pk, product.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Product.objects.exists())
        for page in (
            reverse("products:create", args=[self.sale.pk]),
            reverse("products:edit", args=[self.sale.pk, product.pk]),
            f"/s/{self.seller.public_slug}/",
        ):
            html = self.client.get(page).content.decode()
            for marker in ("data-hf-once", url, "hf-thumbs", "hf-simple"):
                self.assertNotIn(marker, html, page)


class ShopThumbnailTests(SimpleProductBase):
    def setUp(self):
        super().setUp()
        self.live = self.make_sale(live=True, title="Live")
        self.url = f"/s/{self.seller.public_slug}/"

    def add(self, sale, name, *, photos=1, **link):
        product = create_product(owner=self.seller, name=name, price=4321, stock=2)
        for _ in range(photos):
            add_product_image(product=product, image_file=_photo())
        attach_product_to_sale(flash_sale=sale, product=product, **link)
        return product

    def fill(self):
        for n in range(7):
            self.add(self.live, f"Live{n}", photos=2 if n == 0 else 1, display_order=n)
        self.add(self.live, "Retire", is_active=False)
        self.add(self.live, "SansPhoto", photos=0)
        hidden = self.add(self.live, "Masque")
        hidden.is_active = False
        hidden.save()
        self.add(self.sale, "Bientot")

    @ON
    def test_five_first_photos_without_price(self):
        self.fill()
        response = self.client.get(self.url)
        live = response.context["active_sales"][0]
        self.assertEqual([t["name"] for t in live.thumbs], [f"Live{n}" for n in range(5)])
        first = Product.objects.get(name="Live0").primary_image
        self.assertEqual(live.thumbs[0]["url"], get_thumbnail(first.file, THUMB_SMALL)["url"])
        self.assertIn("/thumbs/200/", live.thumbs[0]["url"])
        self.assertEqual([t["name"] for t in response.context["upcoming_sales"][0].thumbs], ["Bientot"])
        html = response.content.decode()
        self.assertEqual(html.count('loading="lazy"'), 6)
        self.assertIn("css/hf-thumbs", html)
        for text in ("4321", "4 321", "FCFA"):
            self.assertNotIn(text, html)

    @ON
    def test_etag_changes_with_the_photos(self):
        product = self.add(self.live, "A")
        # Version de page figee : seul le contenu des vignettes peut changer l'ETag.
        with patch("analytics.services.public_pages.get_page_version", return_value=1):
            before = self.client.get(self.url)["ETag"]
            self.assertEqual(self.client.get(self.url)["ETag"], before)
            product.media.all().delete()
            self.assertNotEqual(self.client.get(self.url)["ETag"], before)

    @ON
    def test_unreadable_photo_is_skipped(self):
        broken = self.add(self.live, "Cassee", display_order=0)
        media = broken.media.get()
        media.file.storage.delete(media.file.name)
        self.add(self.live, "Bonne", display_order=1)
        with self.assertLogs("core.services.thumbnails", level="WARNING"):
            response = self.client.get(self.url)
        self.assertEqual([t["name"] for t in response.context["active_sales"][0].thumbs], ["Bonne"])

    @ON
    def test_one_query_for_all_thumbnails(self):
        self.fill()
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(self.url)
        media = [q for q in ctx.captured_queries if "products_productmedia" in q["sql"]]
        self.assertEqual(len(media), 1, media)


@override_settings(HAYAFLASH_ASSISTED_SALE=True, HAYAFLASH_HEADLINES=True, HAYAFLASH_SIMPLE_PRODUCT=True)
class MixedProductLineTests(SimpleProductBase):
    def publish(self, family, article_type):
        response = self.client.post(
            reverse("products:create", args=[self.sale.pk]),
            {"family": family, "article_type": article_type, "price": "5000",
             "stock_initial": "1", "display_order": str(Product.objects.count())},
        )
        self.assertEqual(response.status_code, 302)

    def test_line_mixes_families(self):
        self.publish("mode", "Robe")
        self.publish("parfums", "Parfum")
        self.publish("bijoux", "Montre")
        self.assertEqual(product_line(self.sale.pk), "Robes · Parfums · Montres")

    def test_old_types_still_counted(self):
        for n, old in enumerate(("Sac", "Huile", "Montre")):
            product = create_product(
                owner=self.seller, name=old, price=100, stock=1, characteristics={"type": old}
            )
            attach_product_to_sale(flash_sale=self.sale, product=product, display_order=n)
        self.assertEqual(product_line(self.sale.pk), "Sacs · Huiles · Montres")

    def test_admin_plural_is_used(self):
        self.publish("mode", "Robe")
        ProductType.objects.filter(code="Robe").update(plural="Jolies robes")
        self.assertEqual(product_line(self.sale.pk), "Jolies robes")
