"""HayaStudio V1 : isolation des boutiques, import, quota, pipeline, repli (SPEC_09 §11)."""

from __future__ import annotations

import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from accounts.models import SellerProfile
from studio.models import StudioAsset, StudioCreation, StudioJob, StudioSettings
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
        self.assertNotIn("a.jpg", a.original.name)  # nom aleatoire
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
