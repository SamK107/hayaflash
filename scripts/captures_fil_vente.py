"""Captures et verifications navigateur du fil de vente anime (hors suite pytest).

    python scripts/captures_fil_vente.py

Autonome : settings de test, base SQLite temporaire, donnees fictives, serveur
local sur un port libre, CSP active (Report-Only). Ne touche a aucune base
existante. Sortie : docs/releases/reports/pending/captures_fil_vente/.
Le script sort en erreur si une verification echoue ou si la console du
navigateur signale une erreur.

Prerequis : pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "releases" / "reports" / "pending" / "captures_fil_vente"
MOBILE = {"viewport": {"width": 360, "height": 740}, "device_scale_factor": 2,
          "is_mobile": True, "has_touch": True}
DESKTOP = {"viewport": {"width": 1366, "height": 800}, "device_scale_factor": 1}
BUYER_PHONE = "+223 76 12 34 87"  # numero fictif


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


BUBBLE = "() => { const m = [...document.querySelectorAll('.hf-feed-msg')].filter(e => +getComputedStyle(e).opacity > .6);" \
         " if (!m.length) return null; const r = m[m.length - 1].getBoundingClientRect();" \
         " return {x: r.x + r.width / 2, y: r.y + r.height / 2, bottom: r.bottom, top: r.top}; }"


class Run:
    def __init__(self, browser, base):
        self.browser, self.base = browser, base
        self.errors: list[str] = []
        self.requests: list[str] = []
        self.checks = 0

    def check(self, condition, label):
        if not condition:
            raise AssertionError(label)
        self.checks += 1
        print("  ok  " + label)

    def page(self, device, buyer=None, reduced=False):
        context = self.browser.new_context(
            locale="fr-FR", service_workers="block",
            reduced_motion="reduce" if reduced else "no-preference", **device,
        )
        if buyer:
            context.add_init_script(
                "localStorage.setItem('hf_buyer_v1', JSON.stringify({name:'Cliente', phone:'%s', address:''}))" % buyer
            )
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and self.errors.append(f"console: {m.text}"))
        page.on("request", lambda r: self.requests.append(f"{r.url} {r.headers} {r.post_data or ''}"))
        return page

    def shot(self, page, name):
        page.screenshot(path=str(OUT / f"{name}.png"))
        print("  capture " + name)

    def welcome_text(self, page):
        page.wait_for_selector(".hf-feed-welcome", state="visible", timeout=10000)
        page.wait_for_timeout(600)
        return page.inner_text(".hf-feed-welcome").strip()

    def three_messages(self, page):
        page.wait_for_function(
            "() => !document.querySelector('.hf-feed-welcome').offsetParent && "
            "document.querySelectorAll('.hf-feed-msg').length >= 3", timeout=25000,
        )
        page.wait_for_timeout(1200)


def scenarios(run: Run, seller, sale) -> None:
    sale_url = f"{run.base}/f/{sale.public_slug}/"
    shop_url = f"{run.base}/s/{seller.public_slug}/"

    print("Mobile 360 px, visiteuse inconnue")
    page = run.page(MOBILE)
    page.goto(sale_url)
    run.check(run.welcome_text(page) == "Bienvenue chez Awa Boutique", "toast generique")
    run.shot(page, "01_mobile_vente_bienvenue_generique")
    run.three_messages(page)
    run.shot(page, "02_mobile_vente_fil")
    texts = page.eval_on_selector_all(".hf-feed-msg", "els => els.map(e => e.textContent.trim())")
    run.check(len(set(texts)) == len(texts), "aucun doublon a l'ecran : " + " | ".join(texts))
    run.check(page.evaluate("document.documentElement.scrollWidth <= 360"), "pas de debordement horizontal")
    box = page.evaluate("() => { const r = document.querySelector('.hf-feed').getBoundingClientRect(); return [r.left, innerHeight - r.bottom, r.width]; }")
    run.check(box[0] == 12 and box[1] == 12 and box[2] <= 300, f"zone en bas a gauche {box}")
    run.check(page.evaluate("document.cookie") == "", "aucun cookie pose")

    # Un bouton « Commander » amene sous le fil reste touchable a travers lui.
    page.evaluate(
        "() => { const b = [...document.querySelectorAll('[id^=order-cta-] button')].pop(); const r = b.getBoundingClientRect();"
        " const f = document.querySelector('.hf-feed').getBoundingClientRect();"
        " window.scrollBy(0, r.top + r.height / 2 - (f.bottom - 60)); }"
    )
    page.wait_for_function(BUBBLE, timeout=15000)
    run.shot(page, "03_mobile_vente_fil_sur_bouton")
    spot = page.evaluate(BUBBLE)
    hit = page.evaluate("p => !!document.elementFromPoint(p.x, p.y).closest('.hf-feed')", spot)
    run.check(hit is False, "le fil ne capte aucun toucher")
    point = page.evaluate(
        "() => { const r = [...document.querySelectorAll('[id^=order-cta-] button')].pop().getBoundingClientRect();"
        " const f = document.querySelector('.hf-feed').getBoundingClientRect();"
        " return {x: f.left + 60, y: r.top + r.height / 2, inside: r.top + r.height / 2 > f.top && r.top + r.height / 2 < f.bottom}; }"
    )
    run.check(point["inside"], "le bouton Commander est sous la zone du fil")
    page.touchscreen.tap(point["x"], point["y"])
    page.get_by_role("button", name="Commander", exact=True).wait_for(state="visible", timeout=5000)
    page.wait_for_timeout(600)
    run.check(True, "un toucher dans la zone du fil ouvre la commande du bouton en dessous")
    covered = page.evaluate(
        "() => { const f = document.querySelector('.hf-feed'); const r = f.getBoundingClientRect();"
        " const e = document.elementFromPoint(r.left + 40, r.bottom - 25); return +getComputedStyle(f).zIndex < 9997 && !!e.closest('.fixed'); }"
    )
    run.check(covered, "le tiroir de commande passe devant le fil")
    run.shot(page, "04_mobile_tiroir_commande_devant_le_fil")

    page.reload()
    page.wait_for_selector(".hf-feed-msg", timeout=10000)
    page.wait_for_timeout(800)
    run.check(not page.is_visible(".hf-feed-welcome"), "pas de second toast dans la meme session")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    run.three_messages(page)
    clear = page.evaluate(
        "() => { const nav = document.querySelector('nav[aria-label=\"Informations légales\"]');"
        " return nav.getBoundingClientRect().bottom <= document.querySelector('.hf-feed').getBoundingClientRect().top + 1; }"
    )
    run.check(clear, "en bas de page, les derniers liens restent au-dessus du fil")
    run.shot(page, "05_mobile_vente_bas_de_page")

    # Bandeau d'installation fixe en bas : le fil se place au-dessus.
    page.evaluate("window.scrollTo(0, 0); localStorage.clear(); window.hfInstallInvite('buyer')")
    page.wait_for_selector("#hf-install-banner", timeout=10000)
    page.wait_for_timeout(1500)
    page.wait_for_function(BUBBLE, timeout=15000)
    gap = page.evaluate(
        "() => document.getElementById('hf-install-banner').getBoundingClientRect().top"
        " - document.querySelector('.hf-feed').getBoundingClientRect().bottom"
    )
    run.check(gap >= 0, f"fil au-dessus du bandeau d'installation (ecart {gap:.0f} px)")
    run.shot(page, "06_mobile_au_dessus_du_bandeau_installation")
    page.click("#hf-install-banner [data-hf=later]")
    page.wait_for_timeout(900)
    run.check(page.evaluate("innerHeight - document.querySelector('.hf-feed').getBoundingClientRect().bottom") == 12,
              "le fil redescend quand le bandeau est ferme")

    # Onglet cache : ni requete, ni nouveau message ; reprise au retour.
    page.evaluate(
        "() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => window.__h});"
        " window.__h = true; document.dispatchEvent(new Event('visibilitychange')); }"
    )
    page.wait_for_timeout(500)
    snapshot = "[...document.querySelectorAll('.hf-feed-msg')].map(e => e.textContent).join('|')"
    before, count = page.evaluate(snapshot), sum("/feed/" in r for r in run.requests)
    state = page.evaluate("getComputedStyle(document.querySelector('.hf-feed-msg')).animationPlayState")
    page.wait_for_timeout(23000)
    run.check(sum("/feed/" in r for r in run.requests) == count, "onglet cache : aucune requete en 23 s")
    run.check(page.evaluate(snapshot) == before and state == "paused", "onglet cache : fil fige")
    page.evaluate("() => { window.__h = false; document.dispatchEvent(new Event('visibilitychange')); }")
    page.wait_for_timeout(1500)
    run.check(sum("/feed/" in r for r in run.requests) == count + 1, "retour sur l'onglet : une requete immediate")
    page.wait_for_timeout(20500)
    run.check(sum("/feed/" in r for r in run.requests) == count + 2, "puis une requete toutes les 20 s")
    page.context.close()

    print("Mobile 360 px, cliente deja connue sur l'appareil")
    start = len(run.requests)
    page = run.page(MOBILE, buyer=BUYER_PHONE)
    page.goto(sale_url)
    run.check(run.welcome_text(page) == "Bienvenue 76******87…", "numero masque, indicatif retire")
    run.shot(page, "07_mobile_bienvenue_numero_masque")
    sent = " ".join(run.requests[start:]).replace("%20", "").replace(" ", "")
    run.check("76123487" not in sent and "hf_buyer" not in sent, "numero absent de toutes les requetes")
    cases = {
        "+223 76 12 34 87": "76******87", "0022376123487": "76******87", "22376123487": "76******87",
        "76 12 34 87": "76******87", "76-12-34-87": "76******87", "+225 07 22 34 56 78": "07******78",
        "+33 6 12 34 56 78": "", "+223 76 12": "", "1234": "", "abc": "", "": "",
    }
    got = page.evaluate(
        "async a => { const d = await (await fetch(a.url)).json();"
        " return Object.fromEntries(a.keys.map(k => [k, window.hfSaleFeedMask(k, d.countries)])); }",
        {"url": f"/f/{sale.public_slug}/feed/", "keys": list(cases)},
    )
    run.check(got == cases, f"masque : {got}")
    page.context.close()

    print("Page boutique et ordinateur")
    page = run.page(MOBILE)
    page.goto(shop_url)
    run.check(run.welcome_text(page) == "Bienvenue chez Awa Boutique", "toast sur la page boutique")
    run.three_messages(page)
    run.shot(page, "08_mobile_boutique_fil")
    page.goto(sale_url)
    page.wait_for_selector(".hf-feed-msg", timeout=10000)
    run.check(not page.is_visible(".hf-feed-welcome"), "boutique puis vente : un seul toast par session")
    page.context.close()
    for url, name in ((sale_url, "09_ordinateur_vente_fil"), (shop_url, "10_ordinateur_boutique_fil")):
        page = run.page(DESKTOP)
        page.goto(url)
        run.welcome_text(page)
        run.three_messages(page)
        run.shot(page, name)
        page.context.close()

    print("Animations reduites")
    page = run.page(MOBILE, reduced=True)
    page.goto(sale_url)
    run.welcome_text(page)
    page.wait_for_selector(".hf-feed-msg", timeout=15000)
    first = page.inner_text(".hf-feed-msg")
    style = page.evaluate("() => { const s = getComputedStyle(document.querySelector('.hf-feed-msg')); return [s.animationName, s.opacity, s.filter]; }")
    run.check(style == ["none", "1", "none"], f"aucune animation {style}")
    run.shot(page, "11_mobile_animations_reduites")
    page.wait_for_timeout(6500)
    run.check(page.locator(".hf-feed-msg").count() == 1 and page.inner_text(".hf-feed-msg") != first,
              "un seul message, remplace toutes les 6 s")

    print("Fin de vente pendant la visite")
    from django.core.cache import cache
    from django.utils import timezone

    type(sale).objects.filter(pk=sale.pk).update(end_time=timezone.now() - timedelta(seconds=1))
    cache.clear()
    page.wait_for_selector(".hf-feed", state="hidden", timeout=25000)
    run.check(page.locator(".hf-feed-msg").count() == 0, "le fil disparait au rafraichissement suivant")
    page.context.close()


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hf-fil-", ignore_cleanup_errors=True) as tmp:
        setup_django(tmp)
        seller, sale = seed()
        base = start_server()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            run = Run(browser, base)
            scenarios(run, seller, sale)
            browser.close()
        from django.db import connections

        connections.close_all()
    for error in run.errors:
        print("ERREUR " + error)
    print(f"{run.checks} verifications, {len(run.errors)} erreur(s) console")
    return 1 if run.errors else 0


if __name__ == "__main__":
    sys.exit(main())
