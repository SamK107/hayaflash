"""Video et verifications navigateur des bulles de la page de vente (hors suite pytest).

    python scripts/captures_fil_vente.py

Autonome : settings de test, base SQLite temporaire, donnees fictives, serveur
local sur un port libre, CSP active (Report-Only). Ne touche a aucune base
existante. Sortie : docs/releases/reports/pending/captures_fil_vente/bulles_360px.webm
(convertie en .mp4 si ffmpeg est present). Sort en erreur si une verification
echoue ou si la console du navigateur signale une erreur.

Prerequis : pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "releases" / "reports" / "pending" / "captures_fil_vente"
MOBILE = {"viewport": {"width": 360, "height": 740}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True}


def setup_django(tmp: str) -> None:
    sys.path.insert(0, str(ROOT))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"  # ORM appele pendant la boucle de Playwright
    from config.settings import test as base

    base.DATABASES["default"]["NAME"] = str(Path(tmp) / "captures.sqlite3")
    base.STATICFILES_DIRS = [ROOT / "static"]
    base.MEDIA_ROOT = Path(tmp) / "media"
    base.SMS_NOTIFICATIONS_ENABLED = False
    base.MIDDLEWARE = [*base.MIDDLEWARE, "csp.middleware.CSPMiddleware"]

    import django

    django.setup()
    from django.core.management import call_command

    call_command("migrate", verbosity=0, interactive=False)


def seed():
    from django.utils import timezone

    from accounts.models import SellerProfile, User
    from flash_sales.models import FlashSale, FlashSaleStatus
    from orders.services.create_order import create_order
    from products.models import ProductVariant
    from products.services.crud import attach_product_to_sale, create_product

    user = User.objects.create_user(phone="+22370000001", password="x", display_name="Awa")
    seller = SellerProfile.objects.create(user=user, business_name="Awa Boutique")
    now = timezone.now()
    sale = FlashSale.objects.create(
        title="Arrivage du samedi",
        description="Sacs, sandales et bijoux : petites quantites.",
        start_time=now - timedelta(minutes=20),
        end_time=now + timedelta(minutes=42),
        status=FlashSaleStatus.LIVE,
        owner=seller,
        delivery_zone="Bamako",
    )
    items = []
    for name, price, promo, stock, colors in (
        ("Sac wax", 15000, 12000, 8, ("Rouge", "Bleu")),
        ("Sandales en cuir", 9000, None, 2, ()),
        ("Bracelet perles", 3500, None, 20, ()),
    ):
        product = create_product(owner=seller, name=name, price=price, stock=stock)
        attach_product_to_sale(flash_sale=sale, product=product, promo_price=promo)
        for color in colors:
            ProductVariant.objects.create(product=product, type="couleur", value=color, stock=3)
        items.append(product)
    for i in range(4):
        create_order({
            "flash_sale_id": sale.pk,
            "customer_name": "Cliente fictive",
            "customer_phone": f"+2237000010{i}",
            "client_request_id": f"captures-{i}",
            "items": [{"product_id": items[0].pk, "quantity": 1}],
            "delivery": {"address_text": "Quartier fictif, rue 1, Bamako", "geo_method": "manual"},
        })
    return seller, sale


def start_server() -> str:
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.handlers.wsgi import WSGIHandler
    from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler

    class Quiet(WSGIRequestHandler):
        def log_message(self, *args):
            pass

    httpd = ThreadedWSGIServer(("127.0.0.1", 0), Quiet)
    httpd.daemon_threads = True
    httpd.set_app(StaticFilesHandler(WSGIHandler()))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}"


# Etat des bulles a l'ecran : rectangles, et ce qu'un toucher au centre atteindrait.
STATE = """() => [...document.querySelectorAll('.hf-feed-msg')]
  .filter(e => e.offsetParent !== null || getComputedStyle(e).visibility !== 'hidden')
  .filter(e => +getComputedStyle(e).opacity > .2)
  .map(e => { const r = e.getBoundingClientRect();
    const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return {text: e.innerText.replace(/\\s+/g, ' '), top: r.top, bottom: r.bottom, width: r.width,
            blocks: !!(hit && hit.closest('.hf-feed'))}; })"""


def overlapping(bubbles) -> bool:
    ordered = sorted(bubbles, key=lambda b: b["top"])
    return any(high["bottom"] > low["top"] + 1 for high, low in zip(ordered, ordered[1:]))


class Run:
    def __init__(self):
        self.errors: list[str] = []
        self.checks = 0
        self.texts: list[str] = []
        self.most = 0
        self.empty = 0      # releves (1/4 s) avec l'ecran libre

    def check(self, condition, label):
        if not condition:
            raise AssertionError(label)
        self.checks += 1
        print("  ok  " + label)

    def watch(self, page, seconds):
        """Observe les bulles : au plus 3, sans chevauchement, jamais cliquables."""
        for _ in range(int(seconds * 4)):
            bubbles = page.evaluate(STATE)
            if overlapping(bubbles):
                page.wait_for_timeout(350)  # poussee en cours : seul le repos compte
                bubbles = page.evaluate(STATE)
            self.most = max(self.most, len(bubbles))
            self.empty += not bubbles
            assert not overlapping(bubbles), f"chevauchement : {bubbles}"
            for bubble in bubbles:
                assert not bubble["blocks"], f"la bulle capte le toucher : {bubble}"
                assert bubble["width"] <= 310, f"trop large : {bubble}"
                if bubble["text"] not in self.texts:
                    self.texts.append(bubble["text"])
            page.wait_for_timeout(250)


def scenario(run: Run, page, base, sale) -> None:
    from orders.services.create_order import create_order
    from products.models import Product

    def order(name, phone):
        create_order({
            "flash_sale_id": sale.pk, "customer_name": "Cliente fictive",
            "customer_phone": phone, "client_request_id": f"video-{phone}",
            "items": [{"product_id": Product.objects.get(name=name).pk, "quantity": 1}],
            "delivery": {"address_text": "Quartier fictif, rue 1, Bamako", "geo_method": "manual"},
        })

    page.goto(f"{base}/f/{sale.public_slug}/")
    run.watch(page, 18)
    order("Sandales en cuir", "+22370000199")
    run.watch(page, 22)
    run.check(run.empty >= 60, f"ecran libre entre les salves ({run.empty / 4:.0f} s)")
    order("Bracelet perles", "+22370000198")

    # Toucher reel sur « Commander » a l'endroit ou se trouve une bulle.
    page.wait_for_function(
        "() => [...document.querySelectorAll('.hf-feed-msg')].some(e => e.innerText.includes('Bracelet'))",
        timeout=45000,
    )
    page.wait_for_timeout(500)
    spot = page.evaluate("""() => { const m = [...document.querySelectorAll('.hf-feed-msg')]
        .map(e => e.getBoundingClientRect()).pop();
        const b = [...document.querySelectorAll('[id^=order-cta-] button')].pop();
        const r = b.getBoundingClientRect();
        window.scrollBy({top: (r.top + r.height / 2) - (m.top + m.height / 2), behavior: 'instant'});
        return true; }""")
    assert spot
    point = page.evaluate("""() => { const m = [...document.querySelectorAll('.hf-feed-msg')].pop().getBoundingClientRect();
        const b = [...document.querySelectorAll('[id^=order-cta-] button')].pop().getBoundingClientRect();
        const x = Math.max(m.left, b.left) + 40, y = m.top + m.height / 2;
        const under = document.elementFromPoint(x, y);
        return {x, y, inBubble: x < m.right && y > m.top && y < m.bottom,
                onButton: !!(under && under.closest('[id^=order-cta-] button'))}; }""")
    run.check(point["inBubble"] and point["onButton"], f"une bulle est au-dessus de « Commander » {point}")
    page.wait_for_timeout(400)
    page.touchscreen.tap(point["x"], point["y"])
    page.wait_for_function("() => document.querySelector('.hf-feed').classList.contains('hf-feed--off')", timeout=5000)
    run.check(True, "le toucher a traverse la bulle : le tiroir de commande est ouvert")
    page.wait_for_timeout(2500)
    run.check(not page.is_visible(".hf-feed"), "bulles masquees pendant la commande")
    run.check(run.most == 3, f"trois messages a la fois, jamais plus (vu : {run.most})")
    run.check(sum("Bienvenue" in t for t in run.texts) == 1, "bienvenue une seule fois")
    run.check(not any(re.search(r"\d{6,}|Cliente", t) for t in run.texts), "ni nom ni numero")
    print("  bulles vues : " + " | ".join(run.texts))


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    run = Run()
    with tempfile.TemporaryDirectory(prefix="hf-fil-", ignore_cleanup_errors=True) as tmp:
        setup_django(tmp)
        _, sale = seed()
        base = start_server()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(
                locale="fr-FR", service_workers="block", record_video_dir=tmp,
                record_video_size=MOBILE["viewport"], **MOBILE,
            )
            page = context.new_page()
            page.on("pageerror", lambda e: run.errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: m.type == "error" and run.errors.append(f"console: {m.text}"))
            try:
                scenario(run, page, base, sale)
            finally:
                context.close()
                video = OUT / "bulles_360px.webm"
                page.video.save_as(str(video))
                browser.close()
        from django.db import connections

        connections.close_all()
    if shutil.which("ffmpeg"):
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-movflags", "+faststart",
             "-pix_fmt", "yuv420p", str(video.with_suffix(".mp4"))],
            check=True,
        )
    for error in run.errors:
        print("ERREUR " + error)
    print(f"{run.checks} verifications, {len(run.errors)} erreur(s) console")
    return 1 if run.errors else 0


if __name__ == "__main__":
    sys.exit(main())
