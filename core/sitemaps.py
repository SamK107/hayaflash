"""
Sitemap XML pour l'indexation des pages publiques HayaFlash.

Ne couvre que les URLs vraiment publiques et destinées à l'indexation :
- accueil marketing
- calendrier public des ventes (/ventes/)
- pages publiques vente flash (/f/<slug>/ — canonique, cf. templates/analytics/flash_sale_public.html)
- pages publiques vendeur (/s/<slug>/)
- pages légales (confidentialité, CGU, mentions légales)

Ne référence PAS /ventes/<slug>/ : ancien doublon de /f/<slug>/, désormais
une simple redirection 301 vers /f/<slug>/ (flash_sales.public_views).
"""

from __future__ import annotations

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from accounts.models import SellerProfile
from flash_sales.models import FlashSale
from flash_sales.services.ordering import live_now_q, upcoming_q
from flash_sales.services.sale_products import listable_sales_q


LEGAL_PAGES = ("legal_privacy", "legal_terms", "legal_notice")


class StaticViewSitemap(Sitemap):
    def items(self):
        return ["home", "flash_sale_calendar", *LEGAL_PAGES]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return 0.3 if item in LEGAL_PAGES else 0.8

    def changefreq(self, item):
        return "yearly" if item in LEGAL_PAGES else "daily"


class FlashSaleSitemap(Sitemap):
    changefreq = "hourly"  # stock/statut change vite pendant une vente live

    def items(self):
        # Seules les ventes visibles publiquement méritent d'être indexées —
        # une vente terminée/annulée n'a plus d'intérêt pour un moteur de
        # recherche et sa page affiche un état "vente terminée".
        return FlashSale.objects.filter(
            live_now_q() | upcoming_q(), listable_sales_q(), owner__is_active=True
        ).order_by("-start_time")

    def location(self, item):
        return reverse("public_flash_sale", kwargs={"slug": item.public_slug})

    def lastmod(self, item):
        return item.updated_at

    def priority(self, item):
        return 0.9 if item.is_live() else 0.6


class SellerSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.5

    def items(self):
        return SellerProfile.objects.filter(is_active=True)

    def location(self, item):
        return reverse("public_seller", kwargs={"slug": item.public_slug})

    def lastmod(self, item):
        return item.updated_at


sitemaps = {
    "static": StaticViewSitemap,
    "flash_sales": FlashSaleSitemap,
    "sellers": SellerSitemap,
}
