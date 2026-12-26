from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from core.countries import validate_international
from analytics.services.abuse import allow_tracking_request, normalize_tracking_source
from analytics.services.public_pages import (
    resolve_flash_sale_public_page,
    resolve_seller_public_page,
)
from analytics.services.seo import build_flash_sale_seo, build_seller_seo
from analytics.services.share_links import validate_whatsapp_redirect_target
from analytics.services.share_tracking import record_whatsapp_share
from analytics.services.view_tracking import (
    record_page_view,
    resolve_share_link_by_token,
)
from flash_sales.services.ordering import MSG_SHOP_UNAVAILABLE


def _apply_public_cache_headers(
    response: HttpResponse, *, etag: str | None
) -> HttpResponse:
    response["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"
    if etag:
        response["ETag"] = f'"{etag}"'
    return response


def _client_accepts_etag(request, etag: str) -> bool:
    if_none_match = request.META.get("HTTP_IF_NONE_MATCH", "")
    return etag and if_none_match.strip('"') == etag


@require_GET
def seller_public_page(request, slug: str):
    context = resolve_seller_public_page(request, slug)
    if context.get("not_found"):
        raise Http404("Vendeur introuvable.")

    source = normalize_tracking_source(request.GET.get("src"))
    share_link = context.get("share_link")
    if share_link is not None:
        record_page_view(request, share_link=share_link, source=source)

    context["seo"] = build_seller_seo(request, context)
    etag = context.get("page_etag")
    if _client_accepts_etag(request, etag):
        response = HttpResponse(status=304)
        return _apply_public_cache_headers(response, etag=etag)

    response = render(request, "analytics/seller_public.html", context)
    return _apply_public_cache_headers(response, etag=etag)


@require_GET
def flash_sale_public_page(request, slug: str):
    context = resolve_flash_sale_public_page(request, slug)
    if context.get("not_found"):
        raise Http404("Vente flash introuvable.")
    if context.get("shop_unavailable"):
        return render(request, "analytics/shop_unavailable.html", status=200)

    source = normalize_tracking_source(request.GET.get("src"))
    share_link = context.get("share_link")
    if share_link is not None:
        record_page_view(request, share_link=share_link, source=source)

    context["seo"] = build_flash_sale_seo(request, context)
    etag = context.get("page_etag")
    if _client_accepts_etag(request, etag):
        response = HttpResponse(status=304)
        return _apply_public_cache_headers(response, etag=etag)

    response = render(request, "analytics/flash_sale_public.html", context)
    return _apply_public_cache_headers(response, etag=etag)


@require_GET
def flash_sale_pulse(request, slug: str):
    """
    GET /f/<slug>/pulse/ -- stock en temps reel + preuve sociale (JSON).

    Interroge par /f/<slug>/ toutes les ~15 s pendant la vente. Public et
    anonyme ; resultat mis en cache 5 s par vente cote serveur
    (analytics.services.live_pulse), jamais cote navigateur/SW (no-store).
    Ne contient aucune donnee personnelle d'acheteur.
    """
    from analytics.services.live_pulse import get_live_pulse
    from flash_sales.models import FlashSale

    flash_sale = get_object_or_404(
        FlashSale.objects.only(
            "id", "public_slug", "status", "start_time", "end_time", "owner_id"
        ),
        public_slug=(slug or "").strip().lower(),
        # Boutique suspendue : 404 avant le cache, aucun chiffre de la vente ne sort.
        owner__is_active=True,
    )
    response = JsonResponse(get_live_pulse(flash_sale))
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def flash_sale_feed(request, slug: str):
    """
    GET /f/<slug>/feed/ -- fil de vente (JSON), interroge toutes les 20 s.

    Public, anonyme, lecture seule ; messages mis en cache 12 s par vente
    (analytics.services.sale_feed), jamais cote navigateur (no-store).
    """
    from analytics.services.sale_feed import get_sale_feed
    from flash_sales.models import FlashSale

    flash_sale = get_object_or_404(
        FlashSale.objects.select_related("owner__user"),
        public_slug=(slug or "").strip().lower(),
        # Boutique suspendue : 404 avant le cache, rien de la vente ne sort.
        owner__is_active=True,
    )
    response = JsonResponse(get_sale_feed(flash_sale))
    response["Cache-Control"] = "no-store"
    return response


@require_GET
def track_whatsapp_share(request):
    """Secure tracked redirect to WhatsApp (mobile + desktop targets)."""
    token = (request.GET.get("ref") or "").strip()
    target = (request.GET.get("to") or "").strip()
    source = normalize_tracking_source(request.GET.get("src") or "whatsapp")

    if not validate_whatsapp_redirect_target(target):
        raise Http404("Destination de redirection invalide.")

    link = resolve_share_link_by_token(token)
    if link is not None:
        record_whatsapp_share(request, share_link=link, source=source)

    return HttpResponse(status=302, headers={"Location": target})


# csrf_exempt : endpoint public appele en fetch par des visiteurs anonymes. Les
# pages publiques (/f/<slug>/) sont mises en cache (Cache-Control public + ETag)
# et ne posent pas de cookie csrftoken : sans exemption, tout "M'alerter"
# d'un visiteur sans cookie finissait en 403 ("Erreur. Reessayez.").
# Risque CSRF nul ici : aucune action liee a la session/utilisateur, simple
# inscription d'un numero, deja limitee par allow_tracking_request().
@csrf_exempt
@require_POST
def flash_sale_interest(request, slug: str):
    """
    POST /f/<slug>/interest/
    Body JSON: { phone, name? }
    Enregistre une réservation d'intérêt pour la prochaine vente du vendeur.
    """
    from flash_sales.models import FlashSale, SaleInterest

    if not allow_tracking_request(request):
        return JsonResponse(
            {"error": "Trop de requêtes. Réessayez plus tard."}, status=429
        )

    flash_sale = get_object_or_404(
        FlashSale.objects.select_related("owner"), public_slug=slug
    )
    if not flash_sale.owner.is_active:
        # Le tiroir « M'alerter » affiche ce message (page ouverte avant la suspension).
        return JsonResponse({"error": MSG_SHOP_UNAVAILABLE}, status=404)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "JSON invalide."}, status=400)

    phone = (data.get("phone") or "").strip()
    name = (data.get("name") or "").strip()[:120]

    if not phone:
        return JsonResponse({"error": "Le téléphone est obligatoire."}, status=400)
    phone, phone_error = validate_international(phone)
    if phone is None:
        return JsonResponse({"error": phone_error}, status=400)

    interest = SaleInterest.objects.create(
        flash_sale=flash_sale,
        phone=phone,
        name=name,
    )

    return JsonResponse({"id": interest.pk, "status": "ok"}, status=201)


@login_required
def flash_sale_qr_view(request, slug: str):
    """Génère le QR Code d'une vente flash (JSON, auth vendeur requis)."""
    from analytics.services.qrcode import generate_flash_sale_qr_b64
    from flash_sales.models import FlashSale
    from flash_sales.services.sale_products import is_empty_sale

    from accounts.access import get_seller_or_none

    seller = get_seller_or_none(request.user)
    if seller is None:
        return JsonResponse({"error": "Profil vendeur requis."}, status=403)
    flash_sale = get_object_or_404(FlashSale, public_slug=slug, owner=seller)
    if is_empty_sale(flash_sale):
        return JsonResponse({"error": "Ajoute d'abord tes produits."}, status=404)
    qr_b64 = generate_flash_sale_qr_b64(flash_sale, request)
    return JsonResponse({"qr": qr_b64, "slug": slug})
