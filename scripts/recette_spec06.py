"""Recette navigateur SPEC_06 rejouable (hors suite pytest) : tests 4 a 10 et 12 du suivi de release.

    python scripts/recette_spec06.py [dossier_captures]

Autonome : settings de test, base SQLite temporaire, comptes et numeros fictifs, serveur local sur un
port libre, drapeaux DISTRIB_ENABLED et CLIENT_CONFIRMATION_ENABLED actives. Ne touche a aucune base
existante, n'envoie rien. Sort en erreur au premier test qui echoue (code 1), 0 si tout passe.

Ne couvre pas : PostgreSQL, Nginx/HTTPS, cache, Celery (test 11 : page d'une vente programmee qui
se met a jour a son heure, a faire sur staging), ni l'envoi reel WhatsApp (seul le lien est controle).

Prerequis : pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import contextlib
import os
import re
import sys
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE = {"viewport": {"width": 390, "height": 800}, "is_mobile": True, "has_touch": True, "locale": "fr-FR",
          "service_workers": "block"}
CUSTOMER_PHONE = "+22370000101"  # numero fictif
GROSSISTE_OM = "+22376005500"  # numero Orange Money fictif du grossiste
GROSSISTE_OM_DISPLAY = "+223 76 00 55 00"

RESULTS: list[tuple[str, bool, str]] = []


def setup_django(tmp: str) -> None:
    sys.path.insert(0, str(ROOT))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"  # ORM appele pendant la boucle de Playwright
    from config.settings import test as base

    # Base SQLite en memoire partagee entre les threads du serveur : aucun fichier cree, donc rien
    # a supprimer ensuite (un fichier reste verrouille sous Windows tant qu'un thread le tient).
    base.DATABASES["default"]["NAME"] = "file:recette_spec06?mode=memory&cache=shared"
    base.DATABASES["default"].setdefault("OPTIONS", {})["uri"] = True
    base.STATICFILES_DIRS = [ROOT / "static"]
    base.MEDIA_ROOT = Path(tmp) / "media"
    base.SMS_NOTIFICATIONS_ENABLED = False
    base.DISTRIB_ENABLED = True
    base.CLIENT_CONFIRMATION_ENABLED = True

    import django

    django.setup()
    from django.core.management import call_command

    call_command("migrate", verbosity=0, interactive=False)


def seed() -> dict:
    """Grossiste, boutique maison, produit importe et alloue, produit propre, vente en cours."""
    from django.test import Client
    from django.utils import timezone

    from accounts.models import SellerProfile, SignupOrigin, User
    from distrib.services import catalog, distributors, invites
    from distrib.services.allocation import allocate, import_product
    from flash_sales.models import FlashSale, FlashSaleStatus
    from products.services.crud import attach_product_to_sale, create_product
    from subscriptions.models import Plan, Subscription

    now = timezone.now()
    admin = User.objects.create_superuser(phone="+22370000099", password="x", display_name="Equipe")
    distributor, _pw = distributors.create_distributor(
        phone="+22370000001", display_name="Issa", business_name="ISSA TOUS EN GROS",
        created_by=admin, orange_money_number=GROSSISTE_OM,
    )
    wp = catalog.create_wholesale_product(
        distributor=distributor, name="MONTRE", wholesale_price=12000, min_retail_price=15000,
        stock_total=15, description="MONTRE MONTRE",
    )
    wawa_user = User.objects.create_user(phone="+22301000001", password="x", display_name="WAWA")
    wawa = SellerProfile.objects.create(
        user=wawa_user, business_name="WAWA", delivery_zones="Bamako, Koulikoro",
        signup_origin=SignupOrigin.TEAM, is_house_shop=True,
    )
    Subscription.objects.update_or_create(
        seller=wawa, defaults={"plan": Plan.PRO, "expires_at": now + timedelta(days=90)},
    )
    invite = invites.invite_reseller(distributor=distributor, display_name="WAWA", phone="+22301000001")
    invites.answer_invite(invite=invite, user=wawa_user, accept=True)
    invite.refresh_from_db()
    imported = import_product(invite=invite, wholesale_product=wp, retail_price=15000, actor=wawa_user)
    allocate(imported=imported, quantity=3, actor=distributor.user)
    own = create_product(owner=wawa, name="SAC ROO", price=20000, stock=5)
    sale = FlashSale.objects.create(
        owner=wawa, title="Vente de recette locale", description="Recette SPEC_06",
        start_time=now - timedelta(minutes=2), end_time=now + timedelta(hours=2),
        status=FlashSaleStatus.LIVE, delivery_zone="Bamako, Koulikoro",
    )
    attach_product_to_sale(flash_sale=sale, product=imported.product, display_order=0)
    attach_product_to_sale(flash_sale=sale, product=own, display_order=1)

    def session(user) -> str:
        client = Client()
        client.force_login(user)
        return client.cookies["sessionid"].value

    return {"slug": sale.public_slug, "wawa": session(wawa_user), "grossiste": session(distributor.user),
            "montre_id": imported.product.pk, "own_id": own.pk}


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
    SERVERS.append(httpd)
    return f"http://127.0.0.1:{httpd.server_address[1]}"


SERVERS: list = []


@contextlib.contextmanager
def release_database():
    """A la sortie : arrete le serveur et ferme les connexions, sinon Windows garde la base
    SQLite verrouillee et le dossier temporaire n'est pas supprime."""
    try:
        yield
    finally:
        for httpd in SERVERS:
            httpd.shutdown()
            httpd.server_close()
        from django.db import connections

        connections.close_all()


def check(label: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((label, bool(ok), detail))
    print(("OK    " if ok else "ECHEC ") + label + (f" -- {detail}" if detail and not ok else ""))


def text(page) -> str:
    return re.sub(r"[ \t]+", " ", page.inner_text("main"))


def place_order(page, base: str, slug: str, button_label: str) -> str:
    """Passe une commande par le tiroir de la page publique ; renvoie le lien /c/<jeton>/."""
    page.goto(f"{base}/f/{slug}/")
    page.get_by_role("button", name=button_label).first.click()
    page.get_by_placeholder("Ex: Mariam Kone").first.fill("Cliente Test Un")
    page.locator("input[type=tel][placeholder='+223 70 00 00 00']").first.fill(CUSTOMER_PHONE)
    page.get_by_placeholder("Quartier, rue, point de repère…").fill("Hamdallaye ACI, rue 12")
    page.get_by_role("button", name="Confirmer la commande").click()
    link = page.locator("a[href*='/c/']").first
    link.wait_for(state="attached", timeout=15000)
    return link.get_attribute("href")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright

    # release_database() se ferme avant le dossier temporaire (ordre inverse d'entree).
    with tempfile.TemporaryDirectory() as tmp, release_database():
        setup_django(tmp)
        data = seed()
        base = start_server()
        slug = data["slug"]
        with sync_playwright() as p:
            browser = p.chromium.launch()

            def context(session=None):
                ctx = browser.new_context(**MOBILE)
                if session:
                    ctx.add_cookies([{"name": "sessionid", "value": session, "url": base}])
                ctx.on("page", lambda pg: pg.on("dialog", lambda d: d.accept()))  # vrais confirm() acceptes
                return ctx

            client_ctx = context()
            shop_ctx = context(data["wawa"])
            grossiste_ctx = context(data["grossiste"])
            client, shop, gros = client_ctx.new_page(), shop_ctx.new_page(), grossiste_ctx.new_page()
            for pg in (client, shop, gros):
                pg.on("dialog", lambda d: d.accept())

            # 4. Commande sur produit grossiste : numero de paiement du grossiste.
            link1 = place_order(client, base, slug, "Commander · 15 000 FCFA")
            client.goto(link1)
            page_text = text(client)
            check("4. commande grossiste : numero Orange Money du grossiste", GROSSISTE_OM_DISPLAY in page_text,
                  page_text[:300])

            # 5. Confirmation par la cliente, vue grossiste et vue boutique.
            gros.goto(f"{base}/distrib/commandes/")
            before = text(gros)
            check("5a. grossiste : confirmation « En attente » avant confirmation", "En attente" in before)
            client.get_by_role("button", name="Oui, je confirme ma commande").click()
            client.wait_for_load_state("networkidle")
            check("5b. page cliente : « Commande confirmée »", "Commande confirmée" in text(client))
            gros.goto(f"{base}/distrib/commandes/")
            check("5c. grossiste : « Confirmée par la cliente »", "Confirmée par la cliente" in text(gros))
            shop.goto(f"{base}/orders/seller/dashboard/")
            shop_text = text(shop)
            check("5d. boutique : « À relancer » present, aucun bouton d'envoi, mention « part du grossiste »",
                  "À relancer" in shop_text and "part du grossiste" in shop_text
                  and "Envoyer la demande de confirmation" not in shop_text, shop_text[:400])

            # 6. Bouton d'envoi : seulement chez le grossiste, lien WhatsApp avec le lien de confirmation.
            order2_link = place_order(client, base, slug, "Commander · 15 000 FCFA")
            gros.goto(f"{base}/distrib/commandes/")
            send = gros.get_by_role("link", name="Envoyer la demande de confirmation").first
            href = send.get_attribute("href") or ""
            token2 = order2_link.rstrip("/").rsplit("/", 1)[-1]
            check("6. grossiste : lien wa.me avec le lien de confirmation de la commande",
                  href.startswith("https://wa.me/") and token2 in href.replace("%3A", ":"), href[:200])

            # 7. Annulation par la cliente : statut et stock rendu (3 - 2 commandes + 1 annulee = 2).
            client.goto(order2_link)
            client.get_by_role("button", name="Annuler ma commande").click()
            client.wait_for_load_state("networkidle")
            check("7a. page cliente : « Cette commande est annulée »", "annulée" in text(client))
            gros.goto(f"{base}/distrib/commandes/")
            check("7b. grossiste : « Annulée par la cliente »", "Annulée par la cliente" in text(gros))
            # /f/ est servie avec « Cache-Control: public, max-age=60 » (voulu) : on la lit dans un
            # navigateur neuf, sans copie en cache, pour voir le stock reel.
            fresh = context().new_page()
            fresh.goto(f"{base}/f/{slug}/")
            public = fresh.inner_text("main")
            fresh.context.close()
            check("7c. stock public rendu : « Plus que 2 ! »", "Plus que 2 !" in public,
                  f"stock en base={_stock(data['montre_id'])} ; page : " + re.sub(r"\s+", " ", public)[150:330])

            # 8. « Livré et payé » : CA du mois et marges dues.
            gros.goto(f"{base}/distrib/commandes/")
            gros.get_by_role("button", name="Livré et payé").first.click()
            gros.wait_for_load_state("networkidle")
            gros.goto(f"{base}/distrib/")
            home = re.sub(r"\s+", " ", gros.inner_text("main"))
            check("8. accueil grossiste : CA 15000 et marges dues 3000",
                  re.search(r"15000 CA du mois", home) and re.search(r"3000 Marges dues", home), home[:400])
            if out:
                gros.screenshot(path=str(out / "recette_8_accueil_grossiste.png"))

            # 9. Produit propre : texte neutre, jamais le numero de connexion.
            link3 = place_order(client, base, slug, "Commander · 20 000 FCFA")
            client.goto(link3)
            own_text = text(client)
            check("9. produit propre : « La boutique te contactera pour le paiement. », aucun numero de connexion",
                  "La boutique te contactera pour le paiement." in own_text
                  and "+223 01 00 00 01" not in own_text and "01000001" not in own_text.replace(" ", ""), own_text[:300])

            # 10. Page du numero de paiement : champs avec cadre.
            shop.goto(f"{base}/seller/numero-paiement/")
            borders = shop.evaluate(
                "() => [...document.querySelectorAll('main input:not([type=hidden]), main select')]"
                ".map(e => { const c = getComputedStyle(e); return [e.name, c.borderTopWidth, c.borderTopStyle]; })")
            check("10. numero de paiement : 3 champs, chacun avec un cadre visible",
                  len(borders) >= 3 and all(float(w[:-2]) >= 1 and s == "solid" for _n, w, s in borders), str(borders))
            if out:
                shop.screenshot(path=str(out / "recette_10_numero_paiement.png"), full_page=True)

            # 12. Publication rapide : refus si le stock a change pendant la saisie.
            shop.goto(f"{base}/seller/flash-sales/{ _sale_pk() }/quick-publish/")
            shop.wait_for_load_state("networkidle")
            seen = shop.evaluate(STOCK_SET, "")  # lit le stock affiche, ne modifie rien
            place_order(client, base, slug, "Commander · 20 000 FCFA")  # le stock reel change ici
            shop.evaluate(STOCK_SET, str(int(seen) + 5))
            shop.get_by_role("button", name=re.compile("Publier")).click()
            try:
                shop.get_by_text("le stock a changé pendant ta saisie").wait_for(timeout=15000)
            except Exception:  # le contenu sera relu et signale l'echec ci-dessous
                pass
            refusal = text(shop)
            check("12. publication rapide : « le stock a changé pendant ta saisie »",
                  "le stock a changé pendant ta saisie" in refusal, refusal[:300])
            if out:
                shop.screenshot(path=str(out / "recette_12_stock_change.png"))

            browser.close()

    failed = [label for label, ok, _ in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} verifications OK ; test 11 (Celery) a faire sur staging.")
    return 1 if failed else 0


STOCK_SET = """(value) => {
  const inputs = [...document.querySelectorAll('main input:not([type=hidden])')];
  // ordre des champs d'une ligne : nom, prix catalogue, prix promo, stock, ordre
  const stock = inputs[inputs.findIndex(i => i.value === 'SAC ROO') + 3];
  const current = stock.value;
  if (value !== '') { stock.value = value; stock.dispatchEvent(new Event('input', {bubbles: true}));
                      stock.dispatchEvent(new Event('change', {bubbles: true})); }
  return current;
}"""


def _stock(product_id: int) -> int:
    from products.models import Product

    return Product.objects.get(pk=product_id).stock_available


def _sale_pk() -> int:
    from flash_sales.models import FlashSale

    return FlashSale.objects.get(title="Vente de recette locale").pk


if __name__ == "__main__":
    sys.exit(main())
