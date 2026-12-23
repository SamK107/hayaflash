"""HayaStudio V1 : isolation des boutiques, import, quota, pipeline, repli (SPEC_09 §11)."""

from __future__ import annotations

import io
import shutil
import tempfile
import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from accounts.models import SellerProfile
from core.validators import MAX_IMAGE_BYTES
from studio.models import ShopBrandKit, StudioAsset, StudioCreation, StudioJob, StudioSettings
from studio.providers.base import CutoutError
from studio.services import images, limits, processing

User = get_user_model()
_MEDIA = tempfile.mkdtemp(prefix="studio_test_")


def _jpeg(size=(400, 300), color=(30, 90, 200), name="p.jpg"):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


class FakeProvider:
    """Detoure un disque central : aucun modele telecharge en CI."""

    name = "fake"

    def cutout(self, image):
        rgba = image.convert("RGBA")
        mask = Image.new("L", rgba.size, 0)
        w, h = rgba.size
        ImageDraw.Draw(mask).ellipse((w * 0.3, h * 0.3, w * 0.7, h * 0.7), fill=255)
        rgba.putalpha(mask)
        return rgba


class FailingProvider:
    name = "boom"

    def cutout(self, image):
        raise CutoutError("modele indisponible")


class EmptyProvider:
    name = "empty"

    def cutout(self, image):
        rgba = image.convert("RGBA")
        rgba.putalpha(Image.new("L", rgba.size, 0))
        return rgba


@override_settings(STUDIO_ENABLED=True, MEDIA_ROOT=_MEDIA)
class StudioBase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    def setUp(self):
        self.ua = User.objects.create_user(phone="+22370000011", password="x", display_name="Awa")
        self.ub = User.objects.create_user(phone="+22370000012", password="x", display_name="Bintou")
        self.staff = User.objects.create_user(phone="+22370000013", password="x", display_name="Eq", is_staff=True)
        self.a = SellerProfile.objects.create(user=self.ua, business_name="Boutique A")
        self.b = SellerProfile.objects.create(user=self.ub, business_name="Boutique B")

    def asset(self, shop, **kw):
        return StudioAsset.objects.create(shop=shop, original=_jpeg(**kw), original_name="p.jpg")


class AccessTests(StudioBase):
    @override_settings(STUDIO_ENABLED=False)
    def test_switched_off_is_404(self):
        self.client.force_login(self.ua)
        self.assertEqual(self.client.get(reverse("studio:home")).status_code, 404)

    def test_anonymous_redirected_to_login(self):
        self.assertEqual(self.client.get(reverse("studio:home")).status_code, 302)

    def test_user_without_shop_is_404(self):
        u = User.objects.create_user(phone="+22370000014", password="x", display_name="Nul")
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("studio:home")).status_code, 404)

    def test_seller_sees_only_own_photos(self):
        mine, other = self.asset(self.a), self.asset(self.b)
        self.client.force_login(self.ua)
        self.assertEqual(self.client.get(reverse("studio:photo", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("studio:photo", args=[other.pk])).status_code, 404)

    def test_files_are_isolated_between_shops(self):
        other = self.asset(self.b)
        self.client.force_login(self.ua)
        url = reverse("studio:file", args=["original", other.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.ub)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertNotIn("public", r["Cache-Control"])

    def test_seller_cannot_use_shop_param_to_reach_another_shop(self):
        other = self.asset(self.b)
        self.client.force_login(self.ua)
        r = self.client.get(reverse("studio:photo", args=[other.pk]), {"shop": self.b.pk})
        self.assertEqual(r.status_code, 404)

    def test_cannot_process_or_delete_other_shop_photo(self):
        other = self.asset(self.b)
        self.client.force_login(self.ua)
        self.assertEqual(self.client.post(reverse("studio:process", args=[other.pk]), {"fmt": "1:1", "background": "white"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("studio:delete_asset", args=[other.pk])).status_code, 404)
        self.assertTrue(StudioAsset.objects.filter(pk=other.pk).exists())

    def test_staff_picks_any_shop(self):
        other = self.asset(self.b)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("studio:home")).status_code, 200)  # selecteur
        r = self.client.get(reverse("studio:photo", args=[other.pk]), {"shop": self.b.pk})
        self.assertEqual(r.status_code, 200)

    def test_staff_unknown_shop_is_404(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("studio:home"), {"shop": 99999}).status_code, 404)


class UploadTests(StudioBase):
    def test_upload_creates_assets_for_own_shop(self):
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:upload"), {"photos": [_jpeg(name="a.jpg"), _jpeg(name="b.jpg")]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(StudioAsset.objects.filter(shop=self.a).count(), 2)
        a = StudioAsset.objects.filter(shop=self.a).first()
        self.assertRegex(a.original.name, r"/[0-9a-f]{32}\.jpg$")  # nom aleatoire, pas le nom envoye
        self.assertEqual((a.width, a.height), (400, 300))

    def test_fake_image_rejected(self):
        self.client.force_login(self.ua)
        bad = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        self.client.post(reverse("studio:upload"), {"photos": [bad]})
        self.assertEqual(StudioAsset.objects.count(), 0)

    def test_batch_limit(self):
        cfg = StudioSettings.get()
        cfg.max_batch = 2
        cfg.save()
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:upload"), {"photos": [_jpeg() for _ in range(3)]})
        self.assertEqual(StudioAsset.objects.count(), 0)

    def test_staff_uploads_into_chosen_shop(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("studio:upload"), {"shop": self.b.pk, "photos": [_jpeg()]})
        self.assertEqual(StudioAsset.objects.filter(shop=self.b).count(), 1)


class QuotaTests(StudioBase):
    def setUp(self):
        super().setUp()
        cfg = StudioSettings.get()
        cfg.daily_limit_per_shop = 1
        cfg.save()

    def test_seller_blocked_after_limit_staff_exempt(self):
        asset = self.asset(self.a)
        StudioJob.objects.create(asset=asset, shop=self.a, status="done")
        with self.assertRaises(limits.QuotaExceeded):
            limits.check_quota(self.a, is_staff=False)
        limits.check_quota(self.a, is_staff=True)

    def test_view_refuses_with_message(self):
        asset = self.asset(self.a)
        StudioJob.objects.create(asset=asset, shop=self.a, status="done")
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:process", args=[asset.pk]), {"fmt": "1:1", "background": "white"}, follow=True)
        self.assertContains(r, "limite")
        self.assertEqual(StudioJob.objects.count(), 1)


class PipelineTests(StudioBase):
    def run_with(self, provider, **params):
        asset = self.asset(self.a)
        job = StudioJob.objects.create(asset=asset, shop=self.a, params=params)
        return asset, processing.run_job(job.pk, provider=provider)

    def test_cutout_produces_webp_in_requested_format(self):
        asset, job = self.run_with(FakeProvider(), fmt="4:5", background="color", color="#112233", shadow=True)
        self.assertEqual(job.status, "done")
        c = StudioCreation.objects.get(job=job)
        self.assertTrue(c.cutout_ok)
        with Image.open(c.image.path) as im:
            self.assertEqual(im.format, "WEBP")
            self.assertEqual(im.size, (1080, 1350))
            self.assertLess(sum(abs(a - b) for a, b in zip(im.convert("RGB").getpixel((3, 3)), (0x11, 0x22, 0x33))), 12)
        self.assertIsNotNone(job.duration_ms)

    def test_original_is_kept_untouched(self):
        asset, job = self.run_with(FakeProvider())
        before = asset.original.read()
        asset.refresh_from_db()
        asset.original.seek(0)
        self.assertEqual(asset.original.read(), before)

    def test_failed_cutout_falls_back_to_original(self):
        asset, job = self.run_with(FailingProvider())
        self.assertEqual(job.status, "done")
        self.assertIn("gardé", job.error_message)
        c = StudioCreation.objects.get(job=job)
        self.assertFalse(c.cutout_ok)

    def test_empty_cutout_falls_back_to_original(self):
        asset, job = self.run_with(EmptyProvider())
        self.assertFalse(StudioCreation.objects.get(job=job).cutout_ok)

    def test_cutout_disabled_keeps_photo(self):
        asset, job = self.run_with(FailingProvider(), cutout=False)
        self.assertEqual(job.error_message, "")
        self.assertEqual(StudioCreation.objects.get(job=job).fmt, "1:1")

    def test_corrupt_original_marks_job_failed_without_crash(self):
        asset = self.asset(self.a)
        with open(asset.original.path, "wb") as fh:
            fh.write(b"corrupt")
        job = StudioJob.objects.create(asset=asset, shop=self.a, params={})
        job = processing.run_job(job.pk, provider=FakeProvider())
        self.assertEqual(job.status, "failed")
        self.assertEqual(StudioCreation.objects.count(), 0)

    def test_finished_job_is_not_reprocessed(self):
        asset, job = self.run_with(FakeProvider())
        processing.run_job(job.pk, provider=FakeProvider())
        self.assertEqual(StudioCreation.objects.filter(job=job).count(), 1)

    def test_view_enqueues_and_runs_eagerly(self):
        asset = self.asset(self.a)
        self.client.force_login(self.ua)
        from unittest import mock

        with mock.patch("studio.services.processing._default_provider", return_value=FakeProvider()):
            r = self.client.post(reverse("studio:process", args=[asset.pk]), {"fmt": "1:1", "background": "white", "cutout": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(StudioJob.objects.get().status, "done")
        self.assertEqual(StudioCreation.objects.filter(shop=self.a).count(), 1)


class ImageOpsTests(StudioBase):
    def test_formats_and_centering(self):
        sub = Image.new("RGBA", (200, 100), (255, 0, 0, 255))
        for fmt, size in images.FORMAT_SIZES.items():
            out = images.compose(sub, fmt=fmt)
            self.assertEqual(out.size, size)
            self.assertEqual(out.getpixel((size[0] // 2, size[1] // 2)), (255, 0, 0))
            self.assertEqual(out.getpixel((2, 2)), (255, 255, 255))

    def test_enhance_changes_pixels_and_keeps_alpha(self):
        img = Image.new("RGBA", (50, 50), (100, 100, 100, 200))
        out = images.enhance(img)
        self.assertEqual(out.mode, "RGBA")
        self.assertEqual(out.getpixel((1, 1))[3], 200)

    def test_parse_hex(self):
        self.assertEqual(images.parse_hex("#0a0B0c"), (10, 11, 12))
        self.assertEqual(images.parse_hex("zzz"), (255, 255, 255))

    def test_export_jpg(self):
        data = images.encode(Image.new("RGB", (10, 10), "red"), "jpg")
        self.assertEqual(Image.open(io.BytesIO(data)).format, "JPEG")


class BrandTests(StudioBase):
    def test_brand_saved_per_shop(self):
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:brand"), {"primary_color": "#aa00bb", "font": "inter", "default_background": "brand"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.a.studio_brand.primary_color, "#AA00BB")
        self.assertFalse(hasattr(self.b, "studio_brand"))

    def test_invalid_color_rejected(self):
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:brand"), {"primary_color": "red", "font": "inter", "default_background": "white"})
        self.assertFalse(hasattr(self.a, "studio_brand") and self.a.studio_brand.pk and self.a.studio_brand.primary_color == "red")


# ───────────────────────── S3 / S4 ─────────────────────────
from datetime import timedelta  # noqa: E402
from unittest import mock  # noqa: E402

from django.utils import timezone  # noqa: E402

from products.models import Product, ProductMedia  # noqa: E402
from studio.services import apply, cleanup, posters, stats  # noqa: E402


def _creation(shop, asset=None, **kw):
    from django.core.files.base import ContentFile

    asset = asset or StudioAsset.objects.create(shop=shop, original=_jpeg(), original_name="p.jpg")
    c = StudioCreation(shop=shop, asset=asset, **kw)
    c.image.save("c.webp", ContentFile(images.encode(Image.new("RGB", (300, 300), (10, 120, 60)), "webp")), save=False)
    c.save()
    return c


def _product(shop, name="Robe wax", price=12000):
    return Product.objects.create(owner=shop, name=name, price=price, stock_initial=5, stock_available=5)


class PosterRenderTests(StudioBase):
    def photo(self):
        return Image.new("RGB", (600, 500), (200, 60, 60))

    def test_all_five_templates_render_with_expected_size(self):
        brand = posters.Brand(color=(30, 90, 200), font="poppins", shop_name="Boutique A")
        data = posters.PosterData(name="Robe wax cintrée très longue pour tester le retour à la ligne", price=12000, old_price=15000,
                                  subtitle="Samedi 12 déc. à 18 h", qr=posters.make_qr("https://hayaflash.com/f/x/"),
                                  items=[("A", 1000), ("B", 2000), ("C", None), ("D", 4000)])
        for kind, size in posters.POSTER_SIZES.items():
            photos = [self.photo()] * (4 if kind == "grid" else 1)
            img = posters.render(kind, brand, data, photos)
            self.assertEqual(img.size, size, kind)

    def test_each_font_choice_loads(self):
        for f in posters.FONT_FILES:
            posters.render("price", posters.Brand(font=f), posters.PosterData(name="x", price=1), [self.photo()])

    def test_discount_percent_and_money(self):
        self.assertEqual(posters.discount_percent(8000, 10000), 20)
        self.assertEqual(posters.discount_percent(10000, 8000), 0)
        self.assertEqual(posters.money(12000), "12 000 FCFA")

    def test_unknown_template_and_no_photo(self):
        with self.assertRaises(ValueError):
            posters.render("zzz", posters.Brand(), posters.PosterData(), [self.photo()])
        with self.assertRaises(ValueError):
            posters.render("price", posters.Brand(), posters.PosterData(), [])


class PosterViewTests(StudioBase):
    def test_price_poster_created_from_creation(self):
        c = _creation(self.a)
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:poster"), {"template": "price", "creations": [c.pk], "name": "Robe", "price": "9000"})
        self.assertEqual(r.status_code, 302)
        p = StudioCreation.objects.get(kind="poster")
        self.assertEqual((p.poster, p.fmt, p.shop_id), ("price", "4:5", self.a.pk))
        with Image.open(p.image.path) as im:
            self.assertEqual(im.size, (1080, 1350))

    def test_prefill_name_and_price_from_product(self):
        prod = _product(self.a, "Robe bleue", 7500)
        c = _creation(self.a, product=prod)
        self.client.force_login(self.ua)
        r = self.client.get(reverse("studio:poster"), {"creation": c.pk})
        self.assertContains(r, "Robe bleue")
        self.assertContains(r, "7500")

    def test_grid_needs_exactly_four(self):
        cs = [_creation(self.a) for _ in range(3)]
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:poster"), {"template": "grid", "creations": [c.pk for c in cs]})
        self.assertContains(r, "exactement 4")
        cs.append(_creation(self.a))
        self.client.post(reverse("studio:poster"), {"template": "grid", "creations": [c.pk for c in cs]})
        self.assertEqual(StudioCreation.objects.filter(kind="poster", fmt="9:16").count(), 1)

    def test_promo_needs_higher_old_price(self):
        c = _creation(self.a)
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:poster"), {"template": "promo", "creations": [c.pk], "name": "x", "price": "5000", "old_price": "4000"})
        self.assertContains(r, "plus grand")
        self.assertFalse(StudioCreation.objects.filter(kind="poster").exists())

    def test_cannot_use_other_shop_creation(self):
        other = _creation(self.b)
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:poster"), {"template": "price", "creations": [other.pk], "name": "x", "price": "1"})
        self.assertFalse(StudioCreation.objects.filter(kind="poster").exists())

    def test_flash_poster_with_sale_qr(self):
        from flash_sales.models import FlashSale

        c = _creation(self.a)
        sale = FlashSale.objects.create(owner=self.a, title="Vente de Noël", start_time=timezone.now() + timedelta(days=1),
                                        end_time=timezone.now() + timedelta(days=1, hours=2))
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:poster"), {"template": "flash", "creations": [c.pk], "sale": sale.pk})
        self.assertEqual(StudioCreation.objects.filter(poster="flash").count(), 1)

    def test_other_shop_sale_rejected(self):
        from flash_sales.models import FlashSale

        c = _creation(self.a)
        sale = FlashSale.objects.create(owner=self.b, title="B", start_time=timezone.now() + timedelta(days=1),
                                        end_time=timezone.now() + timedelta(days=1, hours=2))
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:poster"), {"template": "flash", "creations": [c.pk], "sale": sale.pk})
        self.assertFalse(StudioCreation.objects.filter(poster="flash").exists())


class ApplyTests(StudioBase):
    def test_adds_image_keeps_existing_photos(self):
        prod = _product(self.a)
        ProductMedia.objects.create(product=prod, media_type="image", file=_jpeg(name="old.jpg"), order=0)
        c = _creation(self.a)
        media = apply.apply_to_product(c, prod)
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 2)
        self.assertGreater(media.order, 0)
        c.refresh_from_db()
        self.assertEqual(c.applied_media_id, media.pk)
        self.assertTrue(StudioAsset.objects.filter(pk=c.asset_id).exists())

    def test_primary_becomes_the_main_photo_and_keeps_the_old_one(self):
        prod = _product(self.a)
        old = ProductMedia.objects.create(
            product=prod, media_type="image", file=_jpeg(name="old.jpg"), order=0, is_primary=True)
        media = apply.apply_to_product(_creation(self.a), prod, primary=True)
        prod = Product.objects.get(pk=prod.pk)
        self.assertEqual(prod.primary_image.pk, media.pk)
        old.refresh_from_db()
        self.assertFalse(old.is_primary)
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 2)

    def test_role_comes_from_the_original_file_name(self):
        prod = _product(self.a)
        asset = StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name="06_Sac_Porté.jpg")
        media = apply.apply_to_product(_creation(self.a, asset=asset), prod)
        self.assertEqual(media.role, "porte")
        self.assertEqual(apply.apply_to_product(_creation(self.a), prod).role, "libre")

    def test_other_shop_product_refused(self):
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            apply.apply_to_product(_creation(self.a), _product(self.b))

    def test_double_apply_refused(self):
        from django.core.exceptions import ValidationError

        prod, c = _product(self.a), _creation(self.a)
        apply.apply_to_product(c, prod)
        with self.assertRaises(ValidationError):
            apply.apply_to_product(c, prod)
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 1)

    def test_view_applies_and_isolates(self):
        prod, other = _product(self.a), _product(self.b)
        c = _creation(self.a)
        self.client.force_login(self.ua)
        self.assertEqual(self.client.post(reverse("studio:apply", args=[c.pk]), {"product": other.pk}).status_code, 404)
        self.assertEqual(self.client.post(reverse("studio:apply", args=[c.pk]), {"product": prod.pk}).status_code, 302)
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 1)

    def test_apply_does_not_touch_orders_or_stock(self):
        prod = _product(self.a)
        apply.apply_to_product(_creation(self.a), prod)
        prod.refresh_from_db()
        self.assertEqual(prod.stock_available, 5)


class BatchTests(StudioBase):
    def test_multi_upload_redirects_to_batch_then_process_all(self):
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:upload"), {"photos": [_jpeg(name=f"{i}.jpg") for i in range(3)]})
        self.assertIn("/studio/lot/", r["Location"])
        token = StudioAsset.objects.first().batch
        self.assertEqual(StudioAsset.objects.filter(batch=token).count(), 3)
        with mock.patch("studio.services.processing._default_provider", return_value=FakeProvider()):
            self.client.post(reverse("studio:batch_process", args=[token]), {"fmt": "4:5", "background": "white", "cutout": "on"})
        self.assertEqual(StudioJob.objects.filter(status="done").count(), 3)
        self.assertEqual(StudioCreation.objects.filter(fmt="4:5").count(), 3)
        self.assertEqual(self.client.get(reverse("studio:batch", args=[token])).status_code, 200)
        self.assertEqual(self.client.get(reverse("studio:batch_list", args=[token])).status_code, 200)

    def test_batch_of_other_shop_is_404(self):
        self.client.force_login(self.ub)
        self.client.post(reverse("studio:upload"), {"photos": [_jpeg(), _jpeg()]})
        token = StudioAsset.objects.first().batch
        self.client.force_login(self.ua)
        self.assertEqual(self.client.get(reverse("studio:batch", args=[token])).status_code, 404)
        self.assertEqual(self.client.post(reverse("studio:batch_process", args=[token]), {"fmt": "1:1", "background": "white"}).status_code, 404)

    def test_batch_quota_counts_all_photos(self):
        cfg = StudioSettings.get()
        cfg.daily_limit_per_shop = 2
        cfg.save()
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:upload"), {"photos": [_jpeg(), _jpeg(), _jpeg()]})
        token = StudioAsset.objects.first().batch
        self.client.post(reverse("studio:batch_process", args=[token]), {"fmt": "1:1", "background": "white"})
        self.assertEqual(StudioJob.objects.count(), 0)

    def test_keep_with_product_ignore_and_back_is_safe(self):
        prod = _product(self.a)
        c1, c2 = _creation(self.a), _creation(self.a)
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:review", args=[c1.pk]), {"decision": "keep", "product": prod.pk, "back": "https://evil.example/"})
        self.assertNotIn("evil", r["Location"])
        c1.refresh_from_db()
        self.assertIsNotNone(c1.applied_media_id)
        self.client.post(reverse("studio:review", args=[c2.pk]), {"decision": "ignore"})
        c2.refresh_from_db()
        self.assertEqual(c2.review, "ignored")
        self.client.post(reverse("studio:review", args=[c1.pk]), {"decision": "ignore"})
        c1.refresh_from_db()
        self.assertNotEqual(c1.review, "ignored")  # une image appliquee reste gardee

    def test_review_other_shop_is_404(self):
        other = _creation(self.b)
        self.client.force_login(self.ua)
        self.assertEqual(self.client.post(reverse("studio:review", args=[other.pk]), {"decision": "keep"}).status_code, 404)


class CleanupTests(StudioBase):
    def test_retention_rules(self):
        now = timezone.now()
        ignored_old = _creation(self.a, review="ignored", reviewed_at=now - timedelta(hours=25))
        ignored_new = _creation(self.a, review="ignored", reviewed_at=now - timedelta(hours=1))
        unused_old = _creation(self.a)
        StudioCreation.objects.filter(pk=unused_old.pk).update(created_at=now - timedelta(days=91))
        prod = _product(self.a)
        applied_old = _creation(self.a)
        apply.apply_to_product(applied_old, prod)
        StudioCreation.objects.filter(pk=applied_old.pk).update(created_at=now - timedelta(days=400))
        asset = unused_old.asset
        failed = StudioJob.objects.create(asset=asset, shop=self.a, status="failed")
        StudioJob.objects.filter(pk=failed.pk).update(created_at=now - timedelta(hours=30))
        path = ignored_old.image.path
        res = cleanup.run(now)
        self.assertEqual(res, {"ignored": 1, "unused": 1, "failed_jobs": 1})
        self.assertFalse(StudioCreation.objects.filter(pk__in=[ignored_old.pk, unused_old.pk]).exists())
        self.assertTrue(StudioCreation.objects.filter(pk__in=[ignored_new.pk, applied_old.pk]).count() == 2)
        import os

        self.assertFalse(os.path.exists(path))
        self.assertTrue(StudioAsset.objects.filter(pk=asset.pk).exists())  # originaux toujours gardes

    def test_task_runs(self):
        from studio.tasks import cleanup as task

        self.assertEqual(task.apply().get(), {"ignored": 0, "unused": 0, "failed_jobs": 0})


class StatsAndDownloadTests(StudioBase):
    def test_indicators(self):
        asset = self.asset(self.a)
        StudioJob.objects.create(asset=asset, shop=self.a, status="done", duration_ms=2000)
        StudioJob.objects.create(asset=asset, shop=self.a, status="failed")
        _creation(self.a, cutout_ok=False)
        s = stats.indicators()
        self.assertEqual((s["active_shops"], s["jobs"], s["failed"], s["fallbacks"], s["avg_seconds"]), (1, 2, 1, 1, 2.0))

    def test_indicators_page_staff_only(self):
        self.client.force_login(self.ua)
        self.assertNotEqual(self.client.get(reverse("studio:indicators")).status_code, 200)
        self.client.force_login(self.staff)
        response = self.client.get(reverse("studio:indicators"))
        self.assertContains(response, f'href="{reverse("studio:home")}"')

    def test_download_jpg_and_webp(self):
        c = _creation(self.a)
        self.client.force_login(self.ua)
        r = self.client.get(reverse("studio:file", args=["creation", c.pk]), {"dl": "jpg"})
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(Image.open(io.BytesIO(r.content)).format, "JPEG")
        r = self.client.get(reverse("studio:file", args=["creation", c.pk]), {"dl": "webp"})
        self.assertEqual(Image.open(io.BytesIO(r.content)).format, "WEBP")

    def test_download_isolated(self):
        other = _creation(self.b)
        self.client.force_login(self.ua)
        self.assertEqual(self.client.get(reverse("studio:file", args=["creation", other.pk]), {"dl": "jpg"}).status_code, 404)


class OldBrandRedDataMigrationTests(StudioBase):
    """studio.0005 : seule la couleur restee sur l'ancien defaut exact change."""

    def test_only_the_exact_old_default_is_replaced(self):
        import importlib

        from django.apps import apps

        from studio.models import ShopBrandKit

        old = ShopBrandKit.objects.create(shop=self.a, primary_color="#E63946")
        chosen = ShopBrandKit.objects.create(shop=self.b, primary_color="#E63947")
        importlib.import_module("studio.migrations.0005_reprise_ancien_rouge").reprendre(apps, None)
        old.refresh_from_db()
        chosen.refresh_from_db()
        self.assertEqual((old.primary_color, chosen.primary_color), ("#FF4D2E", "#E63947"))


class NamingConventionRoundTripTests(StudioBase):
    """Studio PRODUIT « produit__vue », photo_matching le LIT : un seul format (fusion multi-images)."""

    def test_every_name_studio_writes_is_read_back_the_same(self):
        from products.services.photo_matching import parse_studio_name
        from studio.services import naming

        for product_name in ("Sac porté", "Robe wax  2024", "Boîte alcool"):
            prod = _product(self.a, product_name)
            for original, role in (("a_face.jpg", "face"), ("a_dos.jpg", "dos"), ("x.jpg", "libre"), ("a_detail.jpg", "detail")):
                asset = StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name=original, product=prod)
                stem = naming.download_stem(_creation(self.a, asset=asset))
                self.assertEqual(parse_studio_name(stem + ".jpg"), (stem.rsplit("__", 1)[0], role), stem)


class DownloadNameTests(StudioBase):
    """Nom des fichiers telecharges : nom-du-produit__vue.jpg (convention de l'envoi groupe)."""

    def photo(self, original_name, product=None, batch=None, **kw):
        asset = StudioAsset.objects.create(
            shop=self.a, original=_jpeg(), original_name=original_name, batch=batch, product=product
        )
        return _creation(self.a, asset=asset, **kw)

    def filename(self, creation, fmt="jpg"):
        self.client.force_login(self.ua)
        r = self.client.get(reverse("studio:file", args=["creation", creation.pk]), {"dl": fmt})
        return r["Content-Disposition"].split('filename="')[1].rstrip('"')

    def test_product_name_is_slugified_and_view_read_from_original_name(self):
        prod = _product(self.a, "Robe d'été_Wax  Dorée")
        c = self.photo("02_Robe_Dos.png", product=prod)
        self.assertEqual(self.filename(c), "robe-dete-wax-doree__dos.jpg")
        self.assertEqual(self.filename(c, "webp"), "robe-dete-wax-doree__dos.webp")

    def test_each_view_with_or_without_accents_else_libre(self):
        prod = _product(self.a, "Robe wax")
        cases = {
            "01_Sac_Face.png": "face",
            "sac-DOS.jpg": "dos",
            "Sac Détail.jpg": "detail",
            "06_Sac_Porté (1).png": "porte",
            "robe-wax__detail-2.jpg": "detail",
            "IMG_1234.jpg": "libre",
            "dossier.jpg": "libre",
        }
        for original, view in cases.items():
            c = self.photo(original, product=prod, batch=uuid.uuid4())
            self.assertEqual(self.filename(c), f"robe-wax__{view}.jpg", original)

    def test_product_attached_to_the_creation_wins(self):
        c = self.photo("dos.jpg", product=_product(self.a, "Ancien"))
        c.product = _product(self.a, "Nouveau")
        c.save(update_fields=["product"])
        self.assertEqual(self.filename(c), "nouveau__dos.jpg")

    def test_no_duplicate_inside_a_batch(self):
        prod, lot = _product(self.a, "Robe wax"), uuid.uuid4()
        photos = [self.photo(n, product=prod, batch=lot) for n in ("dos.jpg", "dos-2.jpg", "face.jpg", "Dos (1).jpg")]
        self.assertEqual(
            [self.filename(c) for c in photos],
            ["robe-wax__dos.jpg", "robe-wax__dos-2.jpg", "robe-wax__face.jpg", "robe-wax__dos-3.jpg"],
        )

    def test_same_photo_processed_twice_without_batch_gets_a_suffix(self):
        first = self.photo("dos.jpg", product=_product(self.a, "Robe wax"))
        second = _creation(self.a, asset=first.asset)
        self.assertEqual(self.filename(second), "robe-wax__dos-2.jpg")

    def test_current_name_kept_without_product_or_usable_name_or_for_a_poster(self):
        no_product = self.photo("dos.jpg")
        unusable = self.photo("dos.jpg", product=_product(self.a, "!!!"))
        poster = self.photo("dos.jpg", product=_product(self.a, "Robe wax"), kind="poster")
        for c in (no_product, unusable, poster):
            self.assertEqual(self.filename(c), f"hayastudio-{c.pk}.jpg")


class EntryPointTests(StudioBase):
    """Acces a Studio sans taper l'adresse : tableau de bord et menu mobile."""

    def links(self):
        self.client.force_login(self.ua)
        html = self.client.get(reverse("seller_home")).content.decode()
        return html.count(f'href="{reverse("studio:home")}"')

    def test_dashboard_button_and_mobile_menu_entry(self):
        self.assertEqual(self.links(), 2)

    @override_settings(STUDIO_ENABLED=False)
    def test_nothing_when_studio_is_off(self):
        self.assertEqual(self.links(), 0)


class MyLotsTests(StudioBase):
    """« Mes lots » : retrouver un lot deja importe depuis l'accueil."""

    def lot(self, shop, photos=3, **kw):
        token = uuid.uuid4()
        assets = [StudioAsset.objects.create(shop=shop, original=_jpeg(), original_name=f"p{i}.jpg", batch=token) for i in range(photos)]
        return token, assets

    def home(self, user=None, **params):
        self.client.force_login(user or self.ua)
        return self.client.get(reverse("studio:home"), params)

    def test_lot_is_listed_with_a_link_and_what_is_left_to_sort(self):
        token, assets = self.lot(self.a, photos=3)
        _creation(self.a, asset=assets[0], review="kept")
        _creation(self.a, asset=assets[1], review="pending")
        r = self.home()
        self.assertContains(r, "Mes lots")
        self.assertContains(r, f'href="{reverse("studio:batch", args=[token])}"')
        self.assertContains(r, "3 photos")
        self.assertContains(r, "2 à trier")

    def test_a_fully_sorted_lot_says_so(self):
        _, assets = self.lot(self.a, photos=2)
        _creation(self.a, asset=assets[0], review="kept")
        _creation(self.a, asset=assets[1], review="ignored")
        self.assertContains(self.home(), "tout est trié")

    def test_a_poster_does_not_hide_a_photo_still_to_sort(self):
        _, assets = self.lot(self.a, photos=1)
        _creation(self.a, asset=assets[0], review="pending")
        _creation(self.a, asset=assets[0], kind="poster", review="kept")
        self.assertContains(self.home(), "1 à trier")

    def test_only_the_shop_own_lots_and_only_real_lots(self):
        other, _ = self.lot(self.b)
        single = self.asset(self.a)
        r = self.home()
        self.assertNotContains(r, "Mes lots")
        self.assertNotContains(r, reverse("studio:batch", args=[other]))
        self.assertEqual(single.batch, None)

    def test_staff_link_keeps_the_chosen_shop(self):
        token, _ = self.lot(self.a)
        r = self.home(self.staff, shop=self.a.pk)
        self.assertContains(r, f'href="{reverse("studio:batch", args=[token])}?shop={self.a.pk}"')

    def test_only_the_twenty_most_recent_lots(self):
        for _ in range(22):
            self.lot(self.a, photos=1)
        self.assertEqual(self.home().content.decode().count("data-studio-lot"), 20)


class KeepFeedbackTests(StudioBase):
    """Apres « Garder » ou « Ignorer », la vendeuse voit clairement ce qui s'est passe."""

    def lot_page(self, c):
        return self.client.get(reverse("studio:batch", args=[c.asset.batch]))

    def make(self):
        token = uuid.uuid4()
        asset = StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name="p.jpg", batch=token)
        return _creation(self.a, asset=asset)

    def post(self, c, **data):
        self.client.force_login(self.ua)
        return self.client.post(
            reverse("studio:review", args=[c.pk]), {"back": reverse("studio:batch", args=[c.asset.batch]), **data}, follow=True)

    def test_keep_without_product_says_so_and_still_offers_the_product(self):
        c = self.make()
        _product(self.a, "Robe wax")
        r = self.post(c, decision="keep")
        self.assertContains(r, "Photo gardée dans HayaStudio")  # message
        self.assertContains(r, "Gardée, pas encore dans un produit")  # etat de la carte
        self.assertContains(r, "Ajouter au produit")  # on peut encore la rattacher
        self.assertNotContains(r, ">Garder<")

    def test_keep_with_product_shows_the_product(self):
        c = self.make()
        prod = _product(self.a, "Robe wax")
        r = self.post(c, decision="keep", product=prod.pk)
        self.assertContains(r, "Ajoutée à « Robe wax »")
        self.assertNotContains(r, "pas encore dans un produit")

    def test_ignore_is_announced(self):
        c = self.make()
        r = self.post(c, decision="ignore")
        self.assertContains(r, "Photo ignorée")

    def test_no_product_in_the_shop_explains_what_to_do(self):
        c = self.make()
        self.client.force_login(self.ua)
        self.assertContains(self.lot_page(c), "pas encore de produit")


class FlowTest(StudioBase):
    """Parcours complet : import -> detourage -> affiche -> appliquer au produit (equivalent client de l'E2E)."""

    def test_import_process_poster_apply(self):
        prod = _product(self.a, "Sac camel", 25000)
        self.client.force_login(self.ua)
        r = self.client.post(reverse("studio:upload"), {"photos": [_jpeg(size=(800, 600))]})
        asset = StudioAsset.objects.get()
        self.assertIn(f"/studio/photo/{asset.pk}/", r["Location"])
        with mock.patch("studio.services.processing._default_provider", return_value=FakeProvider()):
            self.client.post(reverse("studio:process", args=[asset.pk]), {"fmt": "1:1", "background": "white", "cutout": "on", "shadow": "on"})
        photo = StudioCreation.objects.get(kind="photo")
        self.client.post(reverse("studio:poster"), {"template": "new", "creations": [photo.pk], "name": prod.name, "price": "25000"})
        poster = StudioCreation.objects.get(kind="poster")
        self.assertEqual(self.client.get(reverse("studio:creation", args=[poster.pk])).status_code, 200)
        self.client.post(reverse("studio:apply", args=[photo.pk]), {"product": prod.pk, "primary": "on"})
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 1)
        self.assertTrue(StudioAsset.objects.filter(pk=asset.pk).exists())


# ───────────────────────── Detourage douteux et guide ─────────────────────────
from studio.services import quality  # noqa: E402


def _mask(*boxes, alpha=255, size=(200, 200)):
    rgba = Image.new("RGBA", size, (200, 0, 0, 0))
    for box in boxes:
        rgba.paste((200, 0, 0, alpha), box)
    return rgba


class TwoPiecesProvider:
    name = "two"

    def cutout(self, image):
        w, h = image.size
        return _mask((0, 0, w // 4, h), (w // 2, 0, w, h), size=(w, h))


class QualityTests(StudioBase):
    def test_clean_single_piece_is_not_flagged(self):
        self.assertFalse(quality.is_doubtful(_mask((40, 40, 160, 160))))

    def test_two_significant_pieces_are_flagged(self):
        self.assertTrue(quality.is_doubtful(_mask((10, 10, 80, 190), (120, 10, 190, 190))))

    def test_tiny_speck_is_ignored(self):
        self.assertFalse(quality.is_doubtful(_mask((40, 40, 160, 160), (2, 2, 8, 8))))

    def test_semi_transparent_result_is_flagged(self):
        self.assertTrue(quality.is_doubtful(_mask((40, 40, 160, 160), alpha=90)))

    def test_empty_mask_has_no_pieces(self):
        self.assertEqual(quality.measure(_mask()).pieces, 0)

    def test_job_stores_warning_and_pages_show_it_without_blocking(self):
        asset = self.asset(self.a)
        job = StudioJob.objects.create(asset=asset, shop=self.a, params={})
        processing.run_job(job.pk, provider=TwoPiecesProvider())
        c = StudioCreation.objects.get(job=job)
        self.assertTrue(c.quality_warning)
        self.assertTrue(c.cutout_ok)
        self.client.force_login(self.ua)
        for url in (reverse("studio:creation", args=[c.pk]), reverse("studio:photo", args=[asset.pk])):
            self.assertContains(self.client.get(url), "semble incomplet")
        self.assertContains(self.client.get(reverse("studio:creation", args=[c.pk])), "Ajouter au produit")

    def test_batch_list_shows_warning(self):
        import uuid

        asset = self.asset(self.a)
        asset.batch = uuid.uuid4()
        asset.save(update_fields=["batch"])
        _creation(self.a, asset=asset, quality_warning=True)
        self.client.force_login(self.ua)
        self.assertContains(self.client.get(reverse("studio:batch", args=[asset.batch])), "semble incomplet")

    def test_measure_failure_never_fails_the_job(self):
        asset = self.asset(self.a)
        job = StudioJob.objects.create(asset=asset, shop=self.a, params={})
        with mock.patch("studio.services.quality.is_doubtful", side_effect=RuntimeError("x")):
            job = processing.run_job(job.pk, provider=FakeProvider())
        self.assertEqual(job.status, "done")
        self.assertFalse(StudioCreation.objects.get(job=job).quality_warning)

    def test_guide_is_on_the_import_page(self):
        self.client.force_login(self.ua)
        r = self.client.get(reverse("studio:home"))
        for word in ("Comment prendre une bonne photo", "Face", "Dos", "Détail", "Porté"):
            self.assertContains(r, word)


# ───────────────────────── Retour visuel pendant le traitement ─────────────────────────
class WaitingFeedbackTests(StudioBase):
    def pending(self, shop=None, age=0, asset=None):
        asset = asset or self.asset(shop or self.a)
        job = StudioJob.objects.create(asset=asset, shop=asset.shop, status="processing")
        if age:
            StudioJob.objects.filter(pk=job.pk).update(created_at=timezone.now() - timedelta(seconds=age))
        return asset, job

    def test_pending_job_shows_spinner_next_to_text_and_live_region(self):
        asset, job = self.pending()
        self.client.force_login(self.ua)
        for url in (reverse("studio:photo", args=[asset.pk]), reverse("studio:job_status", args=[job.pk])):
            html = self.client.get(url).content.decode()
            self.assertIn("animate-spin", html)
            self.assertIn("data-studio-spinner", html)
            self.assertIn("Traitement en cours", html)  # le texte reste
        self.assertIn('id="studio-result" aria-live="polite"', self.client.get(reverse("studio:photo", args=[asset.pk])).content.decode())

    def test_reassuring_text_only_after_30_seconds(self):
        asset, job = self.pending(age=5)
        self.client.force_login(self.ua)
        self.assertNotContains(self.client.get(reverse("studio:job_status", args=[job.pk])), "peut prendre une minute")
        StudioJob.objects.filter(pk=job.pk).update(created_at=timezone.now() - timedelta(seconds=45))
        self.assertContains(self.client.get(reverse("studio:job_status", args=[job.pk])), "peut prendre une minute")

    def test_finished_job_has_no_spinner(self):
        asset = self.asset(self.a)
        job = StudioJob.objects.create(asset=asset, shop=self.a, status="done")
        self.client.force_login(self.ua)
        self.assertNotContains(self.client.get(reverse("studio:job_status", args=[job.pk])), "animate-spin")

    def _batch(self, n=3, done=1, waiting=True):
        import uuid

        token = uuid.uuid4()
        assets = [self.asset(self.a) for _ in range(n)]
        StudioAsset.objects.filter(pk__in=[a.pk for a in assets]).update(batch=token)
        for a in assets[:done]:
            _creation(self.a, asset=a)
        if waiting:
            StudioJob.objects.create(asset=assets[-1], shop=self.a, status="pending")
        return token, assets

    def test_batch_counter_and_progress(self):
        token, _ = self._batch(n=5, done=3)
        self.client.force_login(self.ua)
        for url in (reverse("studio:batch", args=[token]), reverse("studio:batch_list", args=[token])):
            r = self.client.get(url)
            self.assertContains(r, "3 photos sur 5 traitées")
            self.assertContains(r, 'max="5"')
            self.assertContains(r, "animate-spin")
        self.assertContains(self.client.get(reverse("studio:batch", args=[token])), 'id="batch-wrap" aria-live="polite"')

    def test_batch_counter_singular_and_hidden_before_any_job(self):
        token, _ = self._batch(n=3, done=1, waiting=False)
        self.client.force_login(self.ua)
        self.assertContains(self.client.get(reverse("studio:batch", args=[token])), "1 photo sur 3 traitée")
        token2, _ = self._batch(n=2, done=0, waiting=False)
        r = self.client.get(reverse("studio:batch", args=[token2]))
        self.assertNotContains(r, "photo sur")
        self.assertNotContains(r, "animate-spin")

    def test_failed_photo_counts_as_processed(self):
        token, assets = self._batch(n=2, done=0, waiting=False)
        StudioJob.objects.create(asset=assets[0], shop=self.a, status="failed")
        self.client.force_login(self.ua)
        self.assertContains(self.client.get(reverse("studio:batch", args=[token])), "1 photo sur 2 traitée")

    def test_action_forms_prevent_double_submit(self):
        asset = self.asset(self.a)
        token, _ = self._batch(n=2, done=0, waiting=False)
        _creation(self.a)  # l'affiche n'a de formulaire qu'avec une photo traitée
        self.client.force_login(self.ua)
        for url in (reverse("studio:home"), reverse("studio:photo", args=[asset.pk]), reverse("studio:batch", args=[token]),
                    reverse("studio:poster")):
            html = self.client.get(url).content.decode()
            self.assertIn('data-studio-submit="Envoi…"', html, url)
            self.assertIn("js/hf-studio.js", html, url)
            self.assertNotRegex(html, r'\son(click|submit)=')

    def test_submit_script_is_static_and_declarative(self):
        from pathlib import Path

        from django.conf import settings as dj

        js = (Path(dj.BASE_DIR) / "static" / "js" / "hf-studio.js").read_text(encoding="utf-8")
        self.assertIn("data-studio-submit", js)
        self.assertIn("disabled = true", js)


# ───────────────────────── Envoi impossible et traitements bloqués ─────────────────────────
class DispatchFailureTests(StudioBase):
    DELAY = "studio.tasks.process_job.delay"

    def _batch_of(self, n):
        import uuid

        token = uuid.uuid4()
        assets = [self.asset(self.a) for _ in range(n)]
        StudioAsset.objects.filter(pk__in=[a.pk for a in assets]).update(batch=token)
        return token, assets

    def test_single_photo_send_failure_marks_job_failed_and_can_be_retried(self):
        asset = self.asset(self.a)
        self.client.force_login(self.ua)
        url = reverse("studio:process", args=[asset.pk])
        data = {"background": "white", "color": "#FFFFFF", "fmt": "1:1", "cutout": "on"}
        with mock.patch(self.DELAY, side_effect=OSError("broker indisponible")):
            r = self.client.post(url, data, follow=True)
        self.assertEqual(r.status_code, 200)
        job = StudioJob.objects.get()
        self.assertEqual(job.status, "failed")
        self.assertContains(r, "pas pu démarrer")
        self.assertNotContains(r, "animate-spin")  # plus d'attente sans fin
        self.assertEqual(limits.used_today(self.a), 0)  # le quota n'est pas consommé
        with mock.patch(self.DELAY) as delay:
            self.client.post(url, data)
        delay.assert_called_once()

    def test_batch_send_failure_stops_early_and_stops_polling(self):
        token, assets = self._batch_of(3)
        self.client.force_login(self.ua)
        url = reverse("studio:batch_process", args=[token])
        data = {"background": "white", "color": "#FFFFFF", "fmt": "1:1", "cutout": "on"}
        with mock.patch(self.DELAY, side_effect=OSError("broker indisponible")) as delay:
            self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(delay.call_count, 1)  # on n'insiste pas
        self.assertFalse(StudioJob.objects.filter(status__in=["pending", "processing"]).exists())
        fragment = self.client.get(reverse("studio:batch_list", args=[token]))
        self.assertNotContains(fragment, "hx-trigger")
        self.assertContains(fragment, "pas pu démarrer")
        with mock.patch(self.DELAY) as delay:
            self.client.post(url, data)
        self.assertEqual(delay.call_count, 3)  # les 3 photos repartent

    def test_stale_jobs_expire_and_are_relaunched(self):
        token, assets = self._batch_of(2)
        old = timezone.now() - timedelta(minutes=20)
        waiting = StudioJob.objects.create(asset=assets[0], shop=self.a, status="pending")
        stuck = StudioJob.objects.create(asset=assets[1], shop=self.a, status="processing", started_at=old)
        StudioJob.objects.filter(pk=waiting.pk).update(created_at=old)
        self.client.force_login(self.ua)
        fragment = self.client.get(reverse("studio:batch_list", args=[token]))
        self.assertNotContains(fragment, "hx-trigger")
        self.assertContains(fragment, "pris trop de temps")
        waiting.refresh_from_db()
        stuck.refresh_from_db()
        self.assertEqual((waiting.status, stuck.status), ("failed", "failed"))
        with mock.patch(self.DELAY) as delay:
            self.client.post(reverse("studio:batch_process", args=[token]),
                             {"background": "white", "color": "#FFFFFF", "fmt": "1:1", "cutout": "on"})
        self.assertEqual(delay.call_count, 2)

    def test_recent_job_is_not_expired(self):
        asset = self.asset(self.a)
        job = StudioJob.objects.create(asset=asset, shop=self.a, status="pending")
        self.client.force_login(self.ua)
        self.assertContains(self.client.get(reverse("studio:job_status", args=[job.pk])), "animate-spin")
        job.refresh_from_db()
        self.assertEqual(job.status, "pending")


# ───────────────────────── « Améliorer » ne dénature pas les couleurs ─────────────────────────
class EnhanceColorTests(TestCase):
    def _cutout(self, color, highlight=(78, 76, 80)):
        """Produit sombre détouré : fond transparent (noir sous l'alpha, comme rembg), un léger reflet."""
        img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle((40, 40, 160, 160), fill=color + (255,))
        d.rectangle((60, 60, 90, 80), fill=highlight + (255,))
        return img

    def test_black_product_stays_black_and_neutral(self):
        for color in ((43, 41, 45), (45, 43, 47)):  # mesures du sac en cuir noir, face et dos
            out = images.enhance(self._cutout(color))
            r, g, b, a = out.getpixel((120, 120))
            self.assertEqual(a, 255)
            self.assertLess(max(r, g, b), 60, (r, g, b))  # reste noir
            self.assertLessEqual(max(r, g, b) - min(r, g, b), 6, (r, g, b))  # reste neutre

    def test_transparent_pixels_do_not_change_the_result(self):
        tight = self._cutout((43, 41, 45)).crop((40, 40, 161, 161))
        wide = self._cutout((43, 41, 45))
        a = images.enhance(tight).getpixel((80, 80))
        b = images.enhance(wide).getpixel((120, 120))
        for x, y in zip(a, b, strict=True):
            self.assertAlmostEqual(x, y, delta=1)

    def test_fully_transparent_image_does_not_crash(self):
        out = images.enhance(Image.new("RGBA", (20, 20), (0, 0, 0, 0)))
        self.assertEqual(out.getpixel((5, 5))[3], 0)


class BatchMobileTests(StudioBase):
    def test_batch_card_offers_zoom_and_large_controls(self):
        import uuid

        token = uuid.uuid4()
        asset = self.asset(self.a)
        StudioAsset.objects.filter(pk=asset.pk).update(batch=token)
        _creation(self.a, asset=asset)
        self.client.force_login(self.ua)
        html = self.client.get(reverse("studio:batch", args=[token])).content.decode()
        self.assertEqual(html.count("data-studio-zoom class="), 2)  # original et résultat
        self.assertEqual(html.count("min-h-[44px]"), 8)  # liste, Garder, Ignorer + 3 onglets + « Créer une vente » + réglages repliables
        self.assertNotIn("w-24 h-24", html)
        self.assertIn('hx-preserve="true"', html)  # le choix survit au rafraîchissement


class BatchPhotoSpinnerTests(StudioBase):
    def test_spinner_on_each_photo_being_processed_only(self):
        import uuid

        token = uuid.uuid4()
        assets = [self.asset(self.a) for _ in range(3)]
        StudioAsset.objects.filter(pk__in=[a.pk for a in assets]).update(batch=token)
        for a in assets[:2]:
            StudioJob.objects.create(asset=a, shop=self.a, status="pending")
        self.client.force_login(self.ua)
        html = self.client.get(reverse("studio:batch_list", args=[token])).content.decode()
        self.assertEqual(html.count("data-studio-photo-spinner"), 2)
        self.assertEqual(html.count("Pas encore traitée"), 1)


class LotTabsTests(StudioBase):
    """Le lot est trie en trois onglets : « À trier », « Ajoutées », « Ignorées »."""

    def setUp(self):
        super().setUp()
        token = uuid.uuid4()
        self.lot = [
            _creation(self.a, asset=StudioAsset.objects.create(
                shop=self.a, original=_jpeg(), original_name=f"p{i}.jpg", batch=token))
            for i in range(3)
        ]
        self.token = token
        self.prod = _product(self.a, "Robe wax")
        self.client.force_login(self.ua)

    def page(self, tab=None):
        data = {"onglet": tab} if tab else {}
        return self.client.get(reverse("studio:batch", args=[self.token]), data)

    def test_counts_follow_the_photos(self):
        apply.apply_to_product(self.lot[0], self.prod)
        self.lot[1].review = StudioCreation.Review.IGNORED
        self.lot[1].save()
        r = self.page()
        self.assertContains(r, "À trier (1)")
        self.assertContains(r, "Ajoutées (1)")
        self.assertContains(r, "Ignorées (1)")

    def test_added_photo_leaves_the_to_sort_tab(self):
        apply.apply_to_product(self.lot[0], self.prod)
        self.assertEqual(len(self.page().context["shown"]), 2)
        shown = self.page("ajoutees").context["shown"]
        self.assertEqual([a.pk for a in shown], [self.lot[0].asset_id])
        self.assertContains(self.page("ajoutees"), "Retirer du produit")

    def test_ignored_photo_moves_to_its_tab_and_can_come_back(self):
        self.client.post(reverse("studio:review", args=[self.lot[1].pk]), {
            "decision": "ignore", "back": reverse("studio:batch", args=[self.token])})
        self.assertEqual(len(self.page().context["shown"]), 2)
        self.assertEqual(len(self.page("ignorees").context["shown"]), 1)
        self.client.post(reverse("studio:review", args=[self.lot[1].pk]), {"decision": "restore"})
        self.lot[1].refresh_from_db()
        self.assertEqual(self.lot[1].review, StudioCreation.Review.PENDING)
        self.assertEqual(len(self.page().context["shown"]), 3)

    def test_unknown_tab_falls_back_to_to_sort(self):
        self.assertEqual(self.page("n-importe-quoi").context["tab"], "trier")

    def test_action_returns_to_the_same_tab(self):
        apply.apply_to_product(self.lot[0], self.prod)
        r = self.page("ajoutees")
        self.assertContains(r, f'value="{reverse("studio:batch", args=[self.token])}?onglet=ajoutees"')

    def test_empty_tab_says_so(self):
        self.assertContains(self.page("ajoutees"), "Aucune photo n'est encore dans un produit")


class RemoveFromProductTests(StudioBase):
    """« Retirer du produit » ne supprime que la photo ajoutee par HayaStudio."""

    def setUp(self):
        super().setUp()
        self.prod = _product(self.a, "Robe wax")
        self.own = ProductMedia.objects.create(
            product=self.prod, media_type="image", file=_jpeg(name="own.jpg"), order=0, is_primary=True)
        self.c = _creation(self.a)
        self.media = apply.apply_to_product(self.c, self.prod)
        self.client.force_login(self.ua)

    def test_only_the_studio_photo_is_deleted(self):
        r = self.client.post(reverse("studio:unapply", args=[self.c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(list(ProductMedia.objects.filter(product=self.prod)), [self.own])
        self.own.refresh_from_db()
        self.assertTrue(self.own.is_primary)

    def test_creation_goes_back_to_the_to_sort_state(self):
        self.client.post(reverse("studio:unapply", args=[self.c.pk]))
        self.c.refresh_from_db()
        self.assertEqual((self.c.product_id, self.c.applied_media_id), (None, None))
        self.assertEqual(self.c.review, StudioCreation.Review.PENDING)
        self.assertTrue(StudioAsset.objects.filter(pk=self.c.asset_id).exists())

    def test_it_can_be_added_again(self):
        self.client.post(reverse("studio:unapply", args=[self.c.pk]))
        self.c.refresh_from_db()
        apply.apply_to_product(self.c, self.prod)
        self.assertEqual(ProductMedia.objects.filter(product=self.prod).count(), 2)

    def test_removing_the_primary_promotes_the_next_photo(self):
        c2 = _creation(self.a)
        apply.apply_to_product(c2, self.prod, primary=True)
        self.client.post(reverse("studio:unapply", args=[c2.pk]))
        self.assertEqual(ProductMedia.objects.filter(product=self.prod, is_primary=True).count(), 1)
        self.assertEqual(ProductMedia.objects.filter(product=self.prod).count(), 2)

    def test_other_shop_cannot_remove(self):
        self.client.force_login(self.ub)
        self.assertEqual(self.client.post(reverse("studio:unapply", args=[self.c.pk])).status_code, 404)
        self.assertEqual(ProductMedia.objects.filter(product=self.prod).count(), 2)

    def test_not_applied_is_refused_without_error(self):
        other = _creation(self.a)
        r = self.client.post(reverse("studio:unapply", args=[other.pk]), follow=True)
        self.assertContains(r, "aucun produit")
        self.assertEqual(ProductMedia.objects.filter(product=self.prod).count(), 2)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse("studio:unapply", args=[self.c.pk])).status_code, 405)

    def test_stock_and_orders_are_untouched(self):
        self.client.post(reverse("studio:unapply", args=[self.c.pk]))
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.stock_available, 5)


class NewProductButtonTests(StudioBase):
    def setUp(self):
        super().setUp()
        self.token = uuid.uuid4()
        StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name="p.jpg", batch=self.token)
        self.client.force_login(self.ua)

    def test_no_sale_offers_to_create_one(self):
        r = self.client.get(reverse("studio:batch", args=[self.token]))
        self.assertContains(r, "Créer une vente")
        self.assertContains(r, reverse("flash_sales:create"))

    def test_with_a_sale_links_to_its_product_form(self):
        from datetime import timedelta as td

        from flash_sales.models import FlashSale

        now = timezone.now()
        sale = FlashSale.objects.create(owner=self.a, title="Collection", start_time=now + td(hours=2), end_time=now + td(hours=4))
        r = self.client.get(reverse("studio:batch", args=[self.token]))
        self.assertContains(r, "Créer un produit")
        self.assertContains(r, reverse("products:create", args=[sale.pk]))

    def test_lot_page_links_back_to_my_lots(self):
        r = self.client.get(reverse("studio:batch", args=[self.token]))
        self.assertContains(r, "← Mes lots")


class PosterFormFeedbackTests(StudioBase):
    def setUp(self):
        super().setUp()
        self.cs = [_creation(self.a) for _ in range(3)]
        self.client.force_login(self.ua)

    def test_errors_are_summarised_at_the_top_with_anchors(self):
        r = self.client.post(reverse("studio:poster"), {
            "template": "promo", "creations": [c.pk for c in self.cs], "name": "Robe", "price": "9000", "old_price": "5000"})
        self.assertContains(r, "data-studio-errors")
        self.assertContains(r, "Corrige 2 points")
        self.assertContains(r, 'href="#f-creations"')
        self.assertContains(r, 'href="#f-old_price"')
        self.assertContains(r, 'id="f-old_price"')

    def test_choices_are_kept_after_an_error(self):
        r = self.client.post(reverse("studio:poster"), {
            "template": "promo", "creations": [c.pk for c in self.cs], "price": "9000"})
        self.assertEqual(r.context["current_template"], "promo")
        self.assertEqual(r.context["selected"], {c.pk for c in self.cs})
        self.assertContains(r, 'value="promo" x-model="t" checked')

    def test_photo_count_is_announced(self):
        r = self.client.get(reverse("studio:poster"))
        self.assertContains(r, "choisis 4 photos")
        self.assertContains(r, "choisis 1 photo")

    def test_no_summary_on_a_fresh_form(self):
        self.assertNotContains(self.client.get(reverse("studio:poster")), "data-studio-errors")

    def test_another_poster_link_after_creation(self):
        c = self.cs[0]
        self.client.post(reverse("studio:poster"), {"template": "price", "creations": [c.pk], "name": "Robe", "price": "9000"})
        poster = StudioCreation.objects.get(kind="poster")
        r = self.client.get(reverse("studio:creation", args=[poster.pk]))
        self.assertContains(r, "Créer une autre affiche avec cette photo")
        self.assertContains(r, f"?creation={c.pk}")

    def test_no_another_poster_link_on_a_plain_photo(self):
        r = self.client.get(reverse("studio:creation", args=[self.cs[0].pk]))
        self.assertNotContains(r, "Créer une autre affiche")


class BatchSettingsFoldTests(StudioBase):
    def test_settings_open_only_while_photos_are_left_to_process(self):
        token = uuid.uuid4()
        asset = StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name="p.jpg", batch=token)
        self.client.force_login(self.ua)
        url = reverse("studio:batch", args=[token])
        self.assertContains(self.client.get(url), "data-studio-settings open")
        _creation(self.a, asset=asset)
        self.assertNotContains(self.client.get(url), "data-studio-settings open")


class FlashPosterContentTests(StudioBase):
    """Affiche « Vente flash » : prix de la vente, date reelle, adresse ecrite, QR avec marge."""

    def setUp(self):
        super().setUp()
        from flash_sales.models import FlashSale
        from products.services.crud import attach_product_to_sale

        self.prod = _product(self.a, "Sandale", 10000)
        self.c = _creation(self.a, product=self.prod)
        start = timezone.now() + timedelta(days=1)
        self.sale = FlashSale.objects.create(owner=self.a, title="Arrivage", start_time=start, end_time=start + timedelta(hours=2))
        attach_product_to_sale(flash_sale=self.sale, product=self.prod, promo_price=7000)
        self.client.force_login(self.ua)

    def data(self, **post):
        with mock.patch.object(posters, "render", wraps=posters.render) as render:
            self.client.post(reverse("studio:poster"), {"template": "flash", "creations": [self.c.pk], "sale": self.sale.pk, **post})
        return render.call_args.args[2]

    def test_uses_the_sale_price_even_when_the_form_was_prefilled(self):
        d = self.data(name="Sandale", price="10000")
        self.assertEqual((d.price, d.old_price), (7000, 10000))

    def test_a_price_typed_by_the_seller_wins(self):
        self.assertEqual(self.data(price="6500").price, 6500)

    def test_prints_real_date_hours_and_link(self):
        d = self.data(subtitle="Samedi 25 decembre")
        self.assertRegex(d.subtitle, r", de \d\dh\d\d à \d\dh\d\d$")
        self.assertNotIn("/", d.link)  # seul le nom du site est ecrit sur l'image

    def test_qr_keeps_a_margin_under_it(self):
        brand = posters.Brand(color=(200, 30, 30))
        img = posters.render(
            "flash", brand, posters.PosterData(name="x", price=5, qr=posters.make_qr("https://x/"), link="x.ml"),
            [Image.new("RGB", (300, 300), (10, 10, 10))])
        for y in (1315, 1349):
            self.assertEqual(img.getpixel((120, y)), brand.color)

    def test_creation_page_shares_the_clickable_sale_link(self):
        self.data()
        poster = StudioCreation.objects.get(kind="poster")
        self.assertEqual(poster.sale_id, self.sale.pk)
        r = self.client.get(reverse("studio:creation", args=[poster.pk]))
        self.assertContains(r, "Partager avec le lien")
        self.assertContains(r, f"/f/{self.sale.public_slug}/?s=wa")
        self.assertContains(r, "https://wa.me/?text=")
        self.assertNotContains(r, "Cette vente est terminée")

    def test_ended_sale_is_flagged(self):
        self.data()
        self.sale.end_time = timezone.now() - timedelta(minutes=1)
        self.sale.save(update_fields=["end_time"])
        poster = StudioCreation.objects.get(kind="poster")
        self.assertContains(self.client.get(reverse("studio:creation", args=[poster.pk])), "Cette vente est terminée")

    def test_other_creations_have_no_share_block(self):
        r = self.client.get(reverse("studio:creation", args=[self.c.pk]))
        self.assertNotContains(r, "Partager avec le lien")


class PosterNotOnProductTests(StudioBase):
    def test_a_poster_is_refused_as_a_product_photo(self):
        prod = _product(self.a)
        poster = _creation(self.a, kind="poster")
        self.client.force_login(self.ua)
        self.client.post(reverse("studio:apply", args=[poster.pk]), {"product": prod.pk})
        self.client.post(reverse("studio:review", args=[poster.pk]), {"decision": "keep", "product": prod.pk})
        self.assertEqual(ProductMedia.objects.filter(product=prod).count(), 0)
        page = self.client.get(reverse("studio:creation", args=[poster.pk]))
        self.assertNotContains(page, reverse("studio:apply", args=[poster.pk]))

    def test_the_batch_card_shows_the_photo_not_the_poster(self):
        import uuid

        token = uuid.uuid4()
        asset = StudioAsset.objects.create(shop=self.a, original=_jpeg(), original_name="a.jpg", batch=token)
        photo = _creation(self.a, asset=asset)
        poster = _creation(self.a, asset=asset, kind="poster")
        self.client.force_login(self.ua)
        page = self.client.get(reverse("studio:batch", args=[token]))
        self.assertContains(page, reverse("studio:review", args=[photo.pk]))
        self.assertNotContains(page, reverse("studio:review", args=[poster.pk]))


class SequentialUploadTests(StudioBase):
    """Envoi photo par photo depuis le navigateur (SPEC_09 §14)."""

    def send(self, batch, key, **data):
        data.setdefault("photos", _jpeg())
        return self.client.post(
            reverse("studio:upload"), {"batch": str(batch), "key": key, **data}, HTTP_X_STUDIO_UPLOAD="1"
        )

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client.force_login(self.ua)
        self.batch = uuid.uuid4()

    def test_photos_sent_one_by_one_share_the_batch(self):
        r1 = self.send(self.batch, "k1")
        r2 = self.send(self.batch, "k2")
        self.assertEqual((r1.status_code, r2.status_code), (200, 200))
        self.assertEqual(StudioAsset.objects.filter(shop=self.a, batch=self.batch).count(), 2)
        asset = StudioAsset.objects.get(pk=r1.json()["asset"])
        self.assertEqual(r1.json()["photo_url"], reverse("studio:photo", args=[asset.pk]))
        self.assertEqual(r1.json()["batch_url"], reverse("studio:batch", args=[self.batch]))

    def test_retry_after_lost_answer_creates_no_duplicate(self):
        first = self.send(self.batch, "k1").json()
        again = self.send(self.batch, "k1").json()
        self.assertEqual(again["asset"], first["asset"])
        self.assertEqual(StudioAsset.objects.count(), 1)

    def test_same_key_in_another_shop_is_a_new_photo(self):
        self.send(self.batch, "k1")
        self.client.force_login(self.ub)
        self.send(self.batch, "k1")
        self.assertEqual(StudioAsset.objects.filter(shop=self.b).count(), 1)

    def test_refused_file_is_400_with_the_reason(self):
        big = SimpleUploadedFile("big.jpg", _jpeg().read() + b"0" * MAX_IMAGE_BYTES, content_type="image/jpeg")
        r = self.send(self.batch, "k1", photos=big)
        self.assertEqual(r.status_code, 400)
        self.assertIn("5 Mo", r.json()["error"])
        self.assertEqual(StudioAsset.objects.count(), 0)

    def test_batch_cannot_grow_past_the_limit(self):
        cfg = StudioSettings.get()
        cfg.max_batch = 2
        cfg.save()
        for key in ("k1", "k2"):
            self.send(self.batch, key)
        r = self.send(self.batch, "k3")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(StudioAsset.objects.count(), 2)

    def test_single_photo_makes_no_lot(self):
        r = self.send("", "k1")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(StudioAsset.objects.get().batch)

    def test_batch_identifier_must_be_a_uuid(self):
        self.assertEqual(self.send("nope", "k1").status_code, 400)
        self.assertEqual(StudioAsset.objects.count(), 0)

    def test_fifty_photos_pass(self):
        codes = {self.send(self.batch, f"k{i}").status_code for i in range(50)}
        self.assertEqual(codes, {200})
        self.assertEqual(StudioAsset.objects.filter(batch=self.batch).count(), 50)


class UploadScreenTests(StudioBase):
    def test_screen_announces_the_validator_limit(self):
        self.client.force_login(self.ua)
        html = self.client.get(reverse("studio:home")).content.decode()
        self.assertIn("5 Mo", html)
        self.assertNotIn("10 Mo", html)
        self.assertIn("data-studio-upload", html)
        self.assertIn(f'data-max-bytes="{MAX_IMAGE_BYTES}"', html)
        self.assertIn('data-remaining="30"', html)
        self.assertIn('data-max-batch="50"', html)

    def _lot(self, count):
        token = uuid.uuid4()
        for _ in range(count):
            StudioAsset.objects.filter(pk=self.asset(self.a).pk).update(batch=token)
        cfg = StudioSettings.get()
        cfg.daily_limit_per_shop = 2
        cfg.save()
        return reverse("studio:batch", args=[token])

    def test_batch_page_warns_when_the_lot_exceeds_the_quota(self):
        url = self._lot(3)
        self.client.force_login(self.ua)
        self.assertContains(self.client.get(url), "data-studio-quota-warning")

    def test_no_quota_warning_within_quota_or_for_staff(self):
        url = self._lot(2)
        self.client.force_login(self.ua)
        self.assertNotContains(self.client.get(url), "data-studio-quota-warning")
        StudioSettings.objects.update(daily_limit_per_shop=1)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(url, {"shop": self.a.pk}), "data-studio-quota-warning")


class BrandPreselectionTests(StudioBase):
    def setUp(self):
        super().setUp()
        ShopBrandKit.objects.create(shop=self.a, primary_color="#AA00BB", default_background="brand")
        self.client.force_login(self.ua)

    def assertPreselected(self, url):
        html = self.client.get(url).content.decode()
        self.assertIn('<option value="brand" selected>', html)
        self.assertIn('name="color" value="#AA00BB"', html)

    def test_photo_page(self):
        self.assertPreselected(reverse("studio:photo", args=[self.asset(self.a).pk]))

    def test_batch_page(self):
        token = uuid.uuid4()
        StudioAsset.objects.filter(pk=self.asset(self.a).pk).update(batch=token)
        self.assertPreselected(reverse("studio:batch", args=[token]))
