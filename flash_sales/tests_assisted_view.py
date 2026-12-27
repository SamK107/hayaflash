"""Creation d'une vente sans rien rediger : formulaire, vue, ecran (spec lot B)."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from accounts.models import SellerProfile

from flash_sales.forms_assisted import AssistedSaleForm
from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.assisted import upcoming_slots
from flash_sales.services.crud import clone_flash_sale
from flash_sales.services.phrases import moment_for, title_proposals
from flash_sales.tests_rules import RulesBase, _future_day, _set_plan
from products.services.crud import attach_product_to_sale, create_product
from subscriptions.models import Plan

MARKET_ON = override_settings(HAYAFLASH_MARKET_WINDOWS_ENABLED=True)


def _local(value):
    return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")


def _proposal(category, start):
    local = timezone.localtime(start)
    return title_proposals(
        category, moment_for(start), local.date(), today=local.date() == timezone.localdate()
    )[0]


class FormBase(RulesBase):
    def setUp(self):
        super().setUp()
        _set_plan(self.seller, Plan.PRO)
        self.seller.category = "mode"
        self.seller.save()
        self.value, _, self.start = upcoming_slots(timezone.now())[1]

    def _data(self, **extra):
        data = {"when": self.value, "title": "", "description": "", "duration_preset": "60"}
        data.update(extra)
        return data

    def _form(self, source=None, **extra):
        return AssistedSaleForm(self._data(**extra), seller=self.seller, source_sale=source)


class AssistedFormTests(FormBase):
    def test_slot_sets_start_and_end(self):
        form = self._form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["start_time"], self.start)
        self.assertEqual(form.cleaned_data["end_time"], self.start + timedelta(hours=1))

    def test_missing_duration_means_one_hour(self):
        data = self._data()
        del data["duration_preset"]
        form = AssistedSaleForm(data, seller=self.seller)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["end_time"], self.start + timedelta(hours=1))

    def test_missing_when(self):
        for value in ("", "bientot"):
            form = self._form(when=value)
            self.assertFalse(form.is_valid())
            self.assertEqual(form.errors["when"], ["Choisis quand vendre."])
            self.assertEqual(list(form.errors), ["when"])

    def test_past_slot(self):
        form = self._form(when=_local(timezone.now() - timedelta(minutes=2)))
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["when"], ["Cette heure est passée. Choisis une autre heure."])

    def test_slot_ignores_the_start_time_field(self):
        form = self._form(start_time="2001-01-01T10:00")
        self.assertTrue(form.is_valid(), form.errors)

    def test_autre_requires_start_time(self):
        form = self._form(when="autre")
        self.assertFalse(form.is_valid())
        self.assertIn("start_time", form.errors)
        start = _future_day(4).replace(hour=14)
        form = self._form(when="autre", start_time=_local(start))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["start_time"], start)
        self.assertEqual(form.cleaned_data["title"], "La mode en vente")

    def test_blank_title_takes_first_proposal(self):
        form = self._form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["title"], _proposal("mode", self.start))

    def test_title_limit_32(self):
        self.assertFalse(self._form(title="x" * 33).is_valid())
        self.assertTrue(self._form(title="x" * 32).is_valid())

    def test_rules_still_apply(self):
        day = _future_day(4)
        for hour in (9, 17, 20):
            self._sale(start=day.replace(hour=hour))
        cases = [
            (day.replace(hour=23), "3 ventes ce jour-là", {}),
            (day.replace(hour=9, minute=30), "3 ventes ce jour-là", {}),
            (_future_day(5).replace(hour=9), "120", {"duration_preset": "custom", "custom_duration_minutes": "121"}),
        ]
        for start, text, extra in cases[:2]:
            form = self._form(when=_local(start), **extra)
            self.assertFalse(form.is_valid())
            self.assertIn(text, str(form.errors["start_time"]))
        form = self._form(when=_local(cases[2][0]), **cases[2][2])
        self.assertFalse(form.is_valid())
        self.assertIn("custom_duration_minutes", form.errors)

    def test_overlap_refused(self):
        self._sale(start=self.start)
        form = self._form()
        self.assertFalse(form.is_valid())
        self.assertIn("Choisissez un autre créneau", str(form.errors["start_time"]))

    @MARKET_ON
    def test_default_duration_shortened_to_fit_the_window(self):
        start = _future_day(4).replace(hour=11, minute=30)
        form = self._form(when="autre", start_time=_local(start))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["end_time"], start + timedelta(minutes=30))

    @MARKET_ON
    def test_chosen_two_hours_not_shortened(self):
        start = _future_day(4).replace(hour=11)
        form = self._form(when="autre", start_time=_local(start), duration_preset="120")
        self.assertFalse(form.is_valid())
        self.assertIn("Le marché est ouvert", str(form.errors["start_time"]))

    def test_default_duration_not_shortened_when_switch_off(self):
        start = _future_day(4).replace(hour=11, minute=30)
        form = self._form(when="autre", start_time=_local(start))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["end_time"], start + timedelta(minutes=60))


ON = override_settings(HAYAFLASH_ASSISTED_SALE=True)


class SwitchOffTests(FormBase):
    def test_switch_off_renders_current_screen(self):
        url = reverse("flash_sales:create")
        self.assertTemplateUsed(self.client.get(url), "flash_sales/create.html")
        start = _future_day(4).replace(hour=10)
        resp = self.client.post(url, {"title": "Vente", "start_time": _local(start), "duration_preset": "60"})
        sale = FlashSale.objects.get()
        self.assertRedirects(resp, reverse("flash_sales:detail", args=[sale.pk]), fetch_redirect_response=False)
        self.assertFalse(sale.description_auto)


@ON
class CreateViewTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def _publish(self, **extra):
        resp = self.client.post(self.url, self._data(**extra))
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["form"].errors)
        return resp, FlashSale.objects.latest("pk")

    def test_publish_redirects_to_add_product(self):
        resp, sale = self._publish()
        self.assertRedirects(resp, reverse("products:create", args=[sale.pk]), fetch_redirect_response=False)
        self.assertEqual(
            [str(m) for m in get_messages(resp.wsgi_request)], ["Vente publiée. Ajoute tes produits."]
        )
        self.assertEqual(sale.start_time, self.start)
        self.assertEqual(sale.title, _proposal("mode", self.start))

    def test_empty_description_is_auto_typed_is_manual(self):
        _, sale = self._publish(delivery_zone="ACI 2000")
        self.assertTrue(sale.description_auto)
        self.assertEqual(sale.description, "Livraison à ACI 2000.")
        sale.delete()
        _, sale = self._publish(description="Mes robes", teasers="8 robes")
        self.assertFalse(sale.description_auto)
        self.assertEqual((sale.description, sale.teasers), ("Mes robes", "8 robes"))

    def test_category_and_zone_prefilled(self):
        self.seller.delivery_zones = "Kalaban"
        self.seller.save()
        form = self.client.get(self.url).context["form"]
        self.assertEqual(form["delivery_zone"].value(), "Kalaban")
        self.assertEqual(form["category"].value(), "mode")

    def test_emptied_zone_stays_empty(self):
        self.seller.delivery_zones = "Kalaban"
        self.seller.save()
        _, sale = self._publish(delivery_zone="")
        self.assertEqual(sale.delivery_zone, "")

    def test_quota_reached_still_shows_paywall(self):
        _set_plan(self.seller, Plan.FREE)
        self._old_sales(3)
        self.assertTemplateUsed(self.client.get(self.url), "flash_sales/quota_exceeded.html")


@ON
class ScreenTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def _html(self, resp=None):
        return (resp or self.client.get(self.url)).content.decode()

    def test_screen_order(self):
        sale = self._sale(start=_future_day(9))
        attach_product_to_sale(
            flash_sale=sale, product=create_product(owner=self.seller, name="Robe", price=1000, stock=1)
        )
        html = self._html()
        positions = [
            html.index(text)
            for text in (
                "Refaire ma dernière vente",
                "Quand ?",
                'id="id_title"',
                "Autres idées",
                "Plus d'options",
                "Publier ma vente",
            )
        ]
        self.assertEqual(positions, sorted(positions))

    def test_no_redo_without_previous_sale(self):
        self.assertNotIn("Refaire ma dernière vente", self._html())

    def test_slots_and_no_when_preselected(self):
        html = self._html()
        radios = re.findall(r'<input type="radio" name="when"[^>]*>', html)
        self.assertEqual(len(radios), 4)
        self.assertFalse([r for r in radios if "checked" in r])
        for _, label, _ in upcoming_slots(timezone.now()):
            self.assertIn(escape(label), html)

    def test_title_prefilled_with_two_other_ideas(self):
        html = self._html()
        self.assertIn('value="La mode en vente"', html)
        self.assertIn("Notre vente mode", html)
        self.assertIn("À vendre : la mode", html)

    def test_options_closed_then_opened_when_error_inside(self):
        self.assertNotRegex(self._html(), r'<details class="hf-sa-more"\s+open')
        resp = self.client.post(self.url, self._data(description="x" * 501))
        self.assertRegex(self._html(resp), r'<details class="hf-sa-more"\s+open')

    def test_refusal_keeps_the_choice(self):
        self._sale(start=self.start)
        html = self._html(self.client.post(self.url, self._data()))
        self.assertIn("Choisissez un autre créneau", html)
        self.assertRegex(html, rf'value="{self.value}"[^>]*checked')

    def test_no_inline_script(self):
        html = self._html()
        for attrs in re.findall(r"<script\b([^>]*)>", html):
            self.assertTrue("src=" in attrs or "application/json" in attrs or "ld+json" in attrs, attrs)
        self.assertIn('id="hf-assist-data"', html)

    def test_classes_exist_in_stylesheets(self):
        base = Path(settings.BASE_DIR)
        source = (base / "templates/flash_sales/create_assisted.html").read_text(encoding="utf-8")
        css = "".join(
            (base / path).read_text(encoding="utf-8")
            for path in (
                "static/vendor/tailwind/tailwind-hayaflash.css",
                "static/css/hf-sale-assist.css",
                "templates/partials/_hf_form_styles.html",
            )
        ).replace("\\", "")
        classes = set()
        for value in re.findall(r'class="([^"]*)"', source):
            classes.update(re.sub(r"{%.*?%}", " ", value).split())
        self.assertTrue(classes)
        missing = sorted(c for c in classes if not re.search(rf"\.{re.escape(c)}(?![\w-])", css))
        self.assertEqual(missing, [])

    # -- « Plus d'options » a 360 px (lot E) --------------------------------

    def test_teasers_field_shows_the_whole_example(self):
        tag = re.search(r'<textarea[^>]*name="teasers"[^>]*>', self._html()).group(0)
        rows = int(re.search(r'rows="(\d+)"', tag).group(1))
        example = re.search(r'placeholder="([^"]*)"', tag).group(1)
        self.assertGreater(rows, len(example.split("\n")))

    def test_category_empty_label_is_short(self):
        html = self._html()
        self.assertRegex(html, r'<option value=""[^>]*>Comme ma boutique</option>')
        self.assertNotIn("Type de produits de la boutique", html)

    def test_cover_has_a_big_button_with_name_and_preview(self):
        html = self._html()
        block = re.search(r'<label class="hf-sa-file".*?</label>', html, re.S).group(0)
        for marker in ('data-lucide="image-plus"', "Choisir une photo", 'name="cover_image"'):
            self.assertIn(marker, block)
        self.assertIn('x-text="name"', html)
        self.assertIn(':src="url"', html)

    def test_csrf_enforced_post_succeeds(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        client.get(self.url)
        token = client.cookies["csrftoken"].value
        resp = client.post(self.url, self._data(csrfmiddlewaretoken=token))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(FlashSale.objects.count(), 1)


class RedoTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create") + "?refaire=1")

    def setUp(self):
        super().setUp()
        self.source = self._sale(
            start=timezone.now() - timedelta(days=3),
            status=FlashSaleStatus.COMPLETED,
            title="Mes robes",
            description="Texte à moi",
            delivery_zone="Kati",
            category="beaute",
            max_orders=7,
            teasers="8 robes",
            cover_image="flash_sales/covers/a.jpg",
            description_audio="audio/sales/a.webm",
        )
        self.product = create_product(owner=self.seller, name="Robe", price=8000, stock=0)
        attach_product_to_sale(
            flash_sale=self.source, product=self.product, promo_price=6000, display_order=3
        )

    def _redo_data(self, **extra):
        """Ce que l'ecran pre-rempli poste."""
        form = self.client.get(self.url).context["form"]
        data = {}
        for name in ("title", "description", "delivery_zone", "category", "max_orders", "teasers",
                     "duration_preset", "custom_duration_minutes"):
            value = form[name].value()
            data[name] = "" if value is None else value
        data["when"] = self.value
        data.update(extra)
        return data

    def _redo(self, **extra):
        before = FlashSale.objects.count()
        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(self.url, self._redo_data(**extra))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(FlashSale.objects.count(), before + 1)
        return resp, FlashSale.objects.latest("pk")

    def test_clone_default_unchanged(self):
        clone = clone_flash_sale(sale=self.source, seller=self.seller)
        self.assertEqual(clone.title, "Copie de Mes robes")
        self.assertEqual(clone.end_time - clone.start_time, timedelta(hours=2))
        self.assertAlmostEqual(
            clone.start_time, timezone.now() + timedelta(days=1), delta=timedelta(minutes=1)
        )
        self.assertEqual(clone.teasers, "")

    def test_clone_with_past_start_refused(self):
        past = timezone.now() - timedelta(minutes=2)
        with self.assertRaises(ValidationError):
            clone_flash_sale(
                sale=self.source, seller=self.seller, start_time=past, end_time=past + timedelta(hours=1)
            )

    @ON
    def test_redo_copies_everything_but_date(self):
        resp, sale = self._redo()
        self.assertRedirects(resp, reverse("flash_sales:detail", args=[sale.pk]), fetch_redirect_response=False)
        self.assertEqual(
            [str(m) for m in get_messages(resp.wsgi_request)],
            ["Vente publiée avec les mêmes produits."],
        )
        self.assertNotEqual(sale.title, self.source.title)  # titre toujours recree (§ 7.3)
        for field in ("description", "delivery_zone", "category", "max_orders", "teasers"):
            self.assertEqual(getattr(sale, field), getattr(self.source, field), field)
        self.assertEqual(sale.cover_image.name, self.source.cover_image.name)
        self.assertEqual(sale.description_audio.name, self.source.description_audio.name)
        self.assertEqual(sale.start_time, self.start)
        self.assertEqual(sale.end_time, self.start + timedelta(hours=1))
        self.assertEqual(sale.status, FlashSaleStatus.SCHEDULED)
        self.assertFalse(sale.description_auto)
        link = sale.flash_sale_products.get()
        self.assertEqual((link.product, link.promo_price, link.display_order), (self.product, 6000, 3))
        self.assertEqual(sale.orders.count(), 0)

    @ON
    def test_redo_replaces_proposed_title_keeps_typed_title(self):
        _, sale = self._redo(title="Autre titre")
        self.assertEqual(sale.title, "Autre titre")
        old = "La beauté de lundi soir"
        sale.delete()
        FlashSale.objects.filter(pk=self.source.pk).update(title=old)
        start = _future_day(4).replace(hour=10)
        _, sale = self._redo(title=old, when="autre", start_time=_local(start))
        self.assertEqual(sale.title, "La beauté en vente")

    @ON
    def test_redo_auto_description_recomputed(self):
        FlashSale.objects.filter(pk=self.source.pk).update(description_auto=True)
        _, sale = self._redo()
        self.assertTrue(sale.description_auto)
        self.assertEqual(sale.description, "1 article à 6 000 F. En promo. Livraison à Kati.")

    @ON
    def test_redo_applies_quota_daily_limit_and_overlap(self):
        self._sale(start=self.start)
        resp = self.client.post(self.url, self._redo_data())
        self.assertContains(resp, "Choisissez un autre créneau")
        day = _future_day(6)
        for hour in (9, 17, 20):
            self._sale(start=day.replace(hour=hour))
        resp = self.client.post(self.url, self._redo_data(when=_local(day.replace(hour=23))))
        self.assertContains(resp, "3 ventes ce jour-là")
        _set_plan(self.seller, Plan.FREE)
        self.assertTemplateUsed(self.client.get(self.url), "flash_sales/quota_exceeded.html")

    @ON
    def test_redo_only_own_shop(self):
        other = SellerProfile.objects.create(
            user=get_user_model().objects.create_user(
                phone="+22370000099", password="x", display_name="Autre"
            )
        )
        foreign = FlashSale.objects.create(
            owner=other,
            title="Pas a moi",
            start_time=_future_day(2),
            end_time=_future_day(2) + timedelta(hours=1),
        )
        self.assertEqual(self.client.get(self.url).context["source"], self.source)
        with self.assertRaises(PermissionDenied):
            clone_flash_sale(sale=foreign, seller=self.seller)


@ON
class StaleTitleTests(FormBase):
    url = property(lambda self: reverse("flash_sales:create"))

    def _stale(self, category="mode", index=0):
        """Titre propose pour un autre moment que le creneau choisi."""
        day = timezone.localtime(self.start).date() + timedelta(days=3)
        title = title_proposals(category, "matin", day)[index]
        self.assertNotIn(title, AssistedSaleForm(seller=self.seller).proposals_for(self.value))
        return title

    def _current(self, category="mode"):
        return AssistedSaleForm(seller=self.seller).proposals_for(self.value, category=category)

    def test_stale_title_after_refusal_is_not_typed(self):
        past = _local(timezone.now() - timedelta(minutes=2))
        resp = self.client.post(self.url, self._data(when=past, title=self._stale(index=1)))
        data = resp.context["assist_data"]
        self.assertFalse(data["typed"])
        self.assertEqual(data["title"], "Notre vente mode")
        self.assertContains(resp, 'value="Notre vente mode"')

    def test_typed_title_after_refusal_is_kept(self):
        past = _local(timezone.now() - timedelta(minutes=2))
        resp = self.client.post(self.url, self._data(when=past, title="Mes robes"))
        data = resp.context["assist_data"]
        self.assertTrue(data["typed"])
        self.assertEqual(data["title"], "Mes robes")
        self.assertContains(resp, 'value="Mes robes"')

    def test_stale_title_replaced_at_publication(self):
        self.client.post(self.url, self._data(title=self._stale(index=1)))
        self.assertEqual(FlashSale.objects.get().title, self._current()[1])

    def test_title_follows_the_category(self):
        self.client.post(self.url, self._data(title=self._current()[0], category="beaute"))
        self.assertEqual(FlashSale.objects.get().title, self._current("beaute")[0])

    def test_screen_carries_titles_of_every_category(self):
        resp = self.client.get(self.url)
        data = resp.context["assist_data"]
        self.assertEqual(data["byCategory"]["beaute"][self.value], self._current("beaute"))
        self.assertEqual(data["category"], "mode")
        self.assertContains(resp, '@change="category = $event.target.value"')


@ON
class CustomDurationTests(FormBase):
    def test_hidden_custom_duration_is_ignored(self):
        form = self._form(duration_preset="60", custom_duration_minutes="5")
        self.assertTrue(form.is_valid(), form.errors)

    def test_custom_duration_still_validated(self):
        form = self._form(duration_preset="custom", custom_duration_minutes="5")
        self.assertFalse(form.is_valid())
        self.assertIn("custom_duration_minutes", form.errors)

    def test_hidden_field_is_disabled_on_screen(self):
        resp = self.client.get(reverse("flash_sales:create"))
        self.assertRegex(
            resp.content.decode(),
            r'<input[^>]*name="custom_duration_minutes"[^>]*x-bind:disabled="durationPreset !== &#x27;custom&#x27;"',
        )


@ON
class RedoForeignIdTests(FormBase):
    def test_posted_foreign_identifier_is_ignored(self):
        own = self._sale(start=_future_day(9), title="Ma vente")
        attach_product_to_sale(
            flash_sale=own, product=create_product(owner=self.seller, name="Y", price=1000, stock=1)
        )
        other = SellerProfile.objects.create(
            user=get_user_model().objects.create_user(phone="+22370000098", password="x", display_name="A")
        )
        foreign = FlashSale.objects.create(
            owner=other,
            title="Pas a moi",
            start_time=_future_day(2),
            end_time=_future_day(2) + timedelta(hours=1),
        )
        attach_product_to_sale(
            flash_sale=foreign, product=create_product(owner=other, name="X", price=1000, stock=1)
        )
        url = reverse("flash_sales:create") + f"?refaire={foreign.pk}"
        pk = str(foreign.pk)
        resp = self.client.post(url, self._data(title=own.title, source=pk, sale=pk, source_sale=pk))
        self.assertEqual(resp.status_code, 302)
        copy = FlashSale.objects.filter(owner=self.seller).latest("pk")
        self.assertNotEqual(copy.pk, own.pk)
        self.assertEqual(copy.title, "Ma vente")
        # Seul le produit de la boutique est repris.
        self.assertEqual([link.product.name for link in copy.flash_sale_products.all()], ["Y"])
        self.assertEqual(FlashSale.objects.filter(owner=other).count(), 1)
