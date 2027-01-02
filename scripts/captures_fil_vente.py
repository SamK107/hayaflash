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


def photo(nom: str, couleur: tuple):
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    tampon = BytesIO()
    Image.new("RGB", (800, 800), couleur).save(tampon, "JPEG")
    return SimpleUploadedFile(f"{nom}.jpg", tampon.getvalue(), content_type="image/jpeg")


def seed():
    from django.utils import timezone

    from accounts.models import SellerProfile, User
    from flash_sales.models import FlashSale, FlashSaleStatus
    from orders.services.create_order import create_order
    from products.models import ProductVariant
    from products.services.crud import add_product_image, attach_product_to_sale, create_product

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
    sale.cover_image = photo("couverture_sombre", (25, 22, 30))
    sale.save(update_fields=["cover_image"])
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
        if len(items) < 2:
            add_product_image(product=product, image_file=photo(*(("claire", (235, 225, 205))
                                                                  if not items else ("sombre", (25, 22, 30)))))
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
    from django.conf import settings
    from django.views.static import serve

    class Media(WSGIHandler):
        def get_response(self, request):
            if request.path.startswith(settings.MEDIA_URL):
                return serve(request, request.path[len(settings.MEDIA_URL):], document_root=settings.MEDIA_ROOT)
            return super().get_response(request)

    httpd.set_app(StaticFilesHandler(Media()))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_address[1]}"


# Relevé à chaque image : ce qui est réellement peint d'une bulle (rogné par son
# cadre) ne doit toucher aucun élément cliquable (F-269).
SONDE = """() => {
  const CLIC = 'a[href], button, input, select, textarea, label, summary, audio, video, [role="button"], '
    + '[tabindex]:not([tabindex="-1"]), [\\\\@click], [x-on\\\\:click], img[data-hf-gallery], '
    + '[data-hf-carousel], [data-hf-copy]';
  const s = window.__sonde = { images: 0, visibles: 0, hits: [], max: 0, textes: new Set(), premier: null };
  const debut = performance.now();
  const tour = () => {
    requestAnimationFrame(tour);
    s.images += 1;
    const feed = document.querySelector('.hf-feed');
    if (!feed || getComputedStyle(feed).visibility === 'hidden') return;
    const f = feed.getBoundingClientRect();
    const opacite = +getComputedStyle(feed).opacity;
    const peints = [...feed.querySelectorAll('.hf-feed-msg')].map(m => {
      const r = m.getBoundingClientRect();
      return { t: m.innerText, o: opacite * +getComputedStyle(m).opacity, left: Math.max(r.left, f.left),
        right: Math.min(r.right, f.right), top: Math.max(r.top, f.top), bottom: Math.min(r.bottom, f.bottom) };
    }).filter(r => r.o > .05 && r.bottom - r.top > 2 && r.right - r.left > 2);
    if (!peints.length) return;
    if (s.premier === null) s.premier = performance.now() - debut;
    s.visibles += 1;
    s.max = Math.max(s.max, peints.length);
    peints.forEach(r => s.textes.add(r.t.replace(/\\s+/g, ' ')));
    for (const el of document.querySelectorAll(CLIC)) {
      if (feed.contains(el) || getComputedStyle(el).visibility === 'hidden') continue;
      const e = el.getBoundingClientRect();
      if (!e.width || !e.height) continue;
      for (const r of peints) {
        const dx = Math.min(r.right, e.right) - Math.max(r.left, e.left);
        const dy = Math.min(r.bottom, e.bottom) - Math.max(r.top, e.top);
        if (dx > 1 && dy > 1 && s.hits.length < 20) {
          s.hits.push({ bulle: r.t.replace(/\\s+/g, ' '), element: (el.innerText || el.tagName).slice(0, 40),
            dx: Math.round(dx), dy: Math.round(dy), y: Math.round(scrollY) });
        }
      }
    }
  };
  requestAnimationFrame(tour);
}"""

ETAT = "() => { const s = window.__sonde; return {...s, textes: [...s.textes]}; }"
BULLE = ("() => getComputedStyle(document.querySelector('.hf-feed')).visibility !== 'hidden' "
         "&& document.querySelectorAll('.hf-feed-msg').length > 0")


class Run:
    def __init__(self):
        self.errors: list[str] = []
        self.checks = 0

    def check(self, condition, label):
        if not condition:
            raise AssertionError(label)
        self.checks += 1
        print("  ok  " + label)


def capture(page, y: int, name: str) -> bool:
    """Défile à ``y`` puis attend une bulle à l'écran pour la photographier."""
    page.evaluate("y => window.scrollTo(0, y)", y)
    try:
        page.wait_for_function(BULLE, timeout=30000)
    except Exception:
        page.screenshot(path=str(OUT / f"{name}_sans_bulle.png"))
        print(f"  --  {name} : aucune place libre, aucune bulle (défilement {y})")
        return False
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / f"{name}.png"))
    print(f"  --  {name} : bulle affichée (défilement {y})")
    return True


def scenario(run: Run, page, base, sale) -> None:
    page.goto(f"{base}/f/{sale.public_slug}/")
    page.evaluate(SONDE)
    page.wait_for_function("() => window.__sonde.visibles > 0", timeout=40000)
    premier = page.evaluate("() => window.__sonde.premier")
    run.check(premier >= 6000, f"pas de message avant 7 s ({premier / 1000:.1f} s apres la sonde)")
    print(f"  --  premier message après {premier / 1000:.1f} s")
    page.wait_for_timeout(9000)
    # Défilement continu, aller et retour, pendant apparitions et sorties.
    hauteur = page.evaluate("() => document.body.scrollHeight - innerHeight")
    for tour in range(2):
        for pas in list(range(0, hauteur, 60)) + list(range(hauteur, 0, -90)):
            page.mouse.wheel(0, pas - page.evaluate("() => scrollY"))
            page.wait_for_timeout(120 if tour == 0 else 650)
    # Arrêts tous les 100 px, le temps de voir une salve entrer et sortir.
    places = {}
    for y in range(0, hauteur + 1, 100):
        page.evaluate("y => window.scrollTo(0, y)", y)
        page.wait_for_timeout(600)
        avant = page.evaluate("() => window.__sonde.visibles")
        page.wait_for_timeout(30000)
        places[y] = page.evaluate("() => window.__sonde.visibles") > avant
    etat = page.evaluate(ETAT)
    run.check(not etat["hits"], f"aucune bulle sur un élément cliquable ({etat['visibles']} images "
                                f"avec bulle sur {etat['images']}) {etat['hits'][:4]}")
    libres = [y for y, vu in places.items() if vu]
    print(f"  --  arrêts avec bulles : {len(libres)}/{len(places)} {places}")
    print(f"  --  messages au plus à la fois : {etat['max']}")
    print("  --  bulles vues : " + " | ".join(etat["textes"]))
    if libres:
        capture(page, libres[0], "1_fond_clair")
    sombre = page.evaluate("""() => { const i = [...document.images].find(i => i.src.includes('couverture_sombre'));
        return i ? Math.round(i.getBoundingClientRect().bottom + scrollY - innerHeight + 60) : null; }""")
    if sombre is not None:
        capture(page, max(0, sombre), "2_fond_sombre")
    bouton = page.evaluate("""() => { const b = document.querySelector('[id^=order-cta-] button');
        return b ? Math.round(b.getBoundingClientRect().bottom + scrollY - innerHeight + 70) : null; }""")
    if bouton is not None:
        capture(page, max(0, bouton), "3_zone_boutons")
    partage = page.evaluate("""() => { const b = [...document.querySelectorAll('a')].find(a => a.innerText.includes('Partager sur WhatsApp'));
        return b ? Math.round(b.getBoundingClientRect().bottom + scrollY - innerHeight + 130) : null; }""")
    if partage is not None:
        capture(page, max(0, partage), "4_zone_partage")
    run.check(not page.evaluate(ETAT)["hits"], "toujours aucun chevauchement après les captures")

    # Page boutique : même règle.
    page.goto(f"{base}/s/{sale.owner.public_slug}/")
    page.evaluate(SONDE)
    page.wait_for_function("() => window.__sonde.visibles > 0", timeout=40000)
    hauteur = page.evaluate("() => document.body.scrollHeight - innerHeight")
    for y in list(range(0, hauteur + 1, 80)) + list(range(hauteur, 0, -80)):
        page.mouse.wheel(0, y - page.evaluate("() => scrollY"))
        page.wait_for_timeout(700)
    page.wait_for_timeout(14000)
    etat = page.evaluate(ETAT)
    run.check(not etat["hits"], f"boutique : aucune bulle sur un élément cliquable "
                                f"({etat['visibles']} images avec bulle) {etat['hits'][:4]}")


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
