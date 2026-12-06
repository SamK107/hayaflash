"""E2E Playwright HayaStudio : import -> detourage -> affiche -> appliquer au produit (SPEC_09 S4).

Ignore automatiquement si Playwright n'est pas installe (`pip install pytest-playwright && playwright install chromium`)
ou si HAYASTUDIO_E2E n'est pas pose. Le detourage est remplace par un faux fournisseur (aucun modele charge).
Lancer : HAYASTUDIO_E2E=1 pytest studio/e2e --ds=config.settings.test
"""

from __future__ import annotations

import io
import os
from unittest import mock

import pytest

pytest.importorskip("playwright.sync_api")
pytestmark = [
    pytest.mark.skipif(not os.environ.get("HAYASTUDIO_E2E"), reason="HAYASTUDIO_E2E non pose"),
    pytest.mark.django_db(transaction=True),
]


def test_import_cutout_poster_apply(live_server, settings, tmp_path):
    from django.contrib.auth import get_user_model
    from playwright.sync_api import sync_playwright
    from PIL import Image

    from accounts.models import SellerProfile
    from products.models import Product, ProductMedia
    from studio.tests import FakeProvider

    settings.STUDIO_ENABLED = True
    settings.MEDIA_ROOT = tmp_path
    user = get_user_model().objects.create_user(phone="+22370000077", password="e2e-pass-123", display_name="E2E")
    shop = SellerProfile.objects.create(user=user, business_name="Boutique E2E")
    product = Product.objects.create(owner=shop, name="Sac E2E", price=15000, stock_initial=3, stock_available=3)
    photo = tmp_path / "sac.jpg"
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (160, 90, 40)).save(buf, "JPEG")
    photo.write_bytes(buf.getvalue())

    with mock.patch("studio.services.processing._default_provider", return_value=FakeProvider()), sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 375, "height": 812})
        page.goto(f"{live_server.url}/login/")
        page.fill("input[type=tel]", "+22370000077")
        page.fill("input[type=password]", "e2e-pass-123")
        page.keyboard.press("Enter")
        page.goto(f"{live_server.url}/studio/")
        page.set_input_files("#studio-photos", str(photo))
        page.click("text=Importer")
        page.click("text=Traiter la photo")
        page.wait_for_selector("text=Résultat")
        page.click("img[alt=Résultat]")
        page.select_option("select[name=product]", str(product.pk))
        page.click("text=Ajouter au produit")
        page.wait_for_selector("text=Ajoutée aux photos")
        browser.close()
    assert ProductMedia.objects.filter(product=product).count() == 1
