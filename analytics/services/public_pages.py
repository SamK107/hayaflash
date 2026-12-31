from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.utils import timezone

from accounts.models import SellerProfile
from accounts.services.house_shops import HOUSE_PAYMENT_TEXT, HOUSE_SELLER_TEXT, team_whatsapp_url
from analytics.aggregators.seller_stats import (
    PUBLIC_COUNT_MIN_ORDERS,
    get_seller_public_stats,
    public_order_count,
)
from analytics.services.cache import (
    flash_page_version_key,
    get_page_version,
    seller_page_version_key,
)
from analytics.services.seo import compute_page_etag
from analytics.services.sale_source import with_sale_source
from analytics.services.sale_thumbnails import attach_thumbnails
from analytics.services.share_links import (
    absolute_url,
    build_order_share_urls,
    build_tracked_whatsapp_url,
    build_whatsapp_message,
    build_whatsapp_urls,
    flash_sale_public_path,
    get_or_create_flash_sale_share_link,
    get_or_create_seller_share_link,
    seller_public_path,
)
from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.ordering import ORDERABLE_STATUSES, live_now_q, upcoming_q
from flash_sales.services.description import assisted_sale_enabled
from flash_sales.services.headlines import headlines_enabled
from flash_sales.services.product_line import attach_product_lines, product_line
from flash_sales.services.sale_products import listable_sales_q
from flash_sales.services.refresh import shop_refresh


def _seller_display_name(profile: SellerProfile) -> str:
    return (profile.business_name or profile.user.display_name or "Vendeur").strip()


def _flash_sale_page_state(flash_sale: FlashSale, *, is_live: bool) -> str:
    """
    Etat d'affichage de /f/<slug>/ : "waiting" | "live" | "ended".

    Aligne sur la regle de commande (``is_live()`` = fenetre horaire) et non
    sur le statut seul : une vente encore SCHEDULED dont l'heure d'ouverture
    est passee (Celery beat en retard ou arrete) accepte deja les commandes,
    elle s'affiche donc en "live". Avant ce correctif, la page d'attente
    restait affichee et se rechargeait toutes les 10 s sans fin.
    """
    if flash_sale.status not in ORDERABLE_STATUSES:
        # Annulee, ou fermee/terminee par le vendeur AVANT l'heure de fin :
        # la commande est refusee, la page ne doit pas afficher "en direct".
        return "ended"
    if is_live:
        return "live"
    if (
        flash_sale.status == FlashSaleStatus.SCHEDULED
        and flash_sale.start_time > timezone.now()
    ):
        return "waiting"
    return "ended"


def _ended_sale_context(flash_sale: FlashSale) -> dict[str, Any]:
    """Page d'une vente terminee : preuve sociale + prochaine vente de la boutique.

    Remplace l'affichage des dates / prix / stock (sans interet pour l'acheteur
    une fois la vente finie) par ce qui le fait revenir : ce qui s'est vendu,
    et la prochaine vente (en cours ou programmee) du meme vendeur.
    Les chiffres nuls ne sont pas affiches (pas de "0 article vendu").
    """
    from django.db.models import Count, Sum

    from orders.models import Order, OrderItem, OrderStatus

    orders = Order.objects.filter(flash_sale=flash_sale).exclude(
        status=OrderStatus.CANCELLED
    )
    agg = orders.aggregate(n=Count("id"))
    items_sold = (
        OrderItem.objects.filter(order__in=orders).aggregate(q=Sum("quantity"))["q"] or 0
    )
    interested = flash_sale.interests.count()
    minutes = max(1, int((flash_sale.end_time - flash_sale.start_time).total_seconds() // 60))
    now = timezone.now()
    next_sale = (
        FlashSale.objects.filter(live_now_q(now) | upcoming_q(now), owner_id=flash_sale.owner_id)
        .filter(listable_sales_q())
        .exclude(pk=flash_sale.pk)
        .only("title", "public_slug", "start_time", "end_time", "status")
        .order_by("start_time")
        .first()
    )
    return {
        "ended_stats": {
            "orders": agg["n"] or 0,
            "items_sold": items_sold,
            "interested": interested,
            "duration_minutes": minutes,
        },
        "next_sale": next_sale,
        "next_sale_is_live": bool(next_sale and next_sale.is_live()),
    }


def _initials(name: str) -> str:
    """« BAMBA DIXER » -> « BD » ; vide si le nom ne commence par aucune lettre."""
    words = [w for w in name.split() if w[:1].isalpha()]
    return "".join(w[0] for w in words[:2]).upper()


def resolve_seller_public_page(request: HttpRequest, slug: str) -> dict[str, Any]:
    cleaned = (slug or "").strip().lower()
    if not cleaned or len(cleaned) > 80:
        return {"not_found": True}

    seller = (
        SellerProfile.objects.filter(public_slug=cleaned, is_active=True)
        .select_related("user")
        .only(
            "id",
            "public_slug",
            "business_name",
            "user__display_name",
            "updated_at",
            "avatar",
        )
        .first()
    )
    if seller is None:
        return {"not_found": True}

    version = get_page_version(seller_page_version_key(cleaned))
    stats = get_seller_public_stats(seller.pk)
    now = timezone.now()
    active_sales = list(
        FlashSale.objects.filter(live_now_q(now), listable_sales_q(), owner_id=seller.pk)
        .only("id", "title", "public_slug", "start_time", "end_time")
        .order_by("-start_time")[:12]
    )
    # Ventes programmees (Phase 10.0, decision 23/09) : une boutique qui annonce
    # sa prochaine vente garde l'acheteur (bouton "M'alerter" sur /f/<slug>/).
    upcoming_sales = list(
        FlashSale.objects.filter(upcoming_q(now), listable_sales_q(), owner_id=seller.pk)
        .only("id", "title", "public_slug", "start_time", "end_time")
        .order_by("start_time")[:6]
    )

    attach_product_lines(active_sales + upcoming_sales)
    thumbs_tag = ""
    if getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False):  # corrections du 27/12
        attach_thumbnails(active_sales + upcoming_sales)
        thumbs_tag = "".join(
            f":{s.pk}=" + ",".join(t["url"] for t in s.thumbs)
            for s in active_sales + upcoming_sales
        )
    # Accroches (lot F) : titre et ligne de produits font partie de l'empreinte.
    lines_tag = ""
    if headlines_enabled():
        lines_tag = "".join(
            f":{s.title}/{s.product_line}" for s in active_sales + upcoming_sales
        )

    share_link = get_or_create_seller_share_link(seller=seller)
    seller_path = seller_public_path(seller.public_slug)
    seller_url = absolute_url(request, seller_path)
    wa = build_whatsapp_urls(
        message=build_whatsapp_message(
            headline=f"Boutique {_seller_display_name(seller)} sur HayaFlash",
            url=seller_url,
        )
    )
    whatsapp_tracked = build_tracked_whatsapp_url(
        request,
        share_token=share_link.token,
        whatsapp_url=wa["mobile"],
        source="whatsapp",
    )

    etag = compute_page_etag(
        slug=cleaned,
        version=version,
        extra=(
            f"{stats['total_orders']}:{len(active_sales)}:{seller.avatar.name}:"
            f"{_seller_display_name(seller)}:"
            + ",".join(f"{s.pk}@{s.start_time:%Y%m%d%H%M}" for s in upcoming_sales)
            + lines_tag
            + thumbs_tag
            + (":maison" if seller.is_house_shop else "")
        ),
    )

    return {
        "not_found": False,
        "seller_name": _seller_display_name(seller),
        "seller_slug": seller.public_slug,
        "seller_id": seller.pk,
        "house_shop": seller.is_house_shop,
        "shop_avatar_url": seller.avatar.url if seller.avatar else "",
        "shop_initials": _initials(_seller_display_name(seller)),
        "headlines_css": headlines_enabled(),
        "thumbs_css": bool(thumbs_tag),
        "active_sales": active_sales,
        "upcoming_sales": upcoming_sales,
        "refresh": shop_refresh(active_sales, upcoming_sales),
        "total_orders": stats["total_orders"],
        "products_sold": stats["products_sold"],
        "show_counts": stats["total_orders"] >= PUBLIC_COUNT_MIN_ORDERS,
        "seller_url": seller_url,
        "whatsapp_url": whatsapp_tracked,
        "whatsapp_mobile_url": wa["mobile"],
        "whatsapp_desktop_url": wa["desktop"],
        "share_link": share_link,
        "share_token": share_link.token,
        "page_etag": etag,
        "page_version": version,
    }


def resolve_flash_sale_public_page(request: HttpRequest, slug: str) -> dict[str, Any]:
    cleaned = (slug or "").strip().lower()
    if not cleaned or len(cleaned) > 80:
        return {"not_found": True}

    flash_sale = (
        FlashSale.objects.filter(public_slug=cleaned)
        .select_related("owner__user")
        .first()
    )
    if flash_sale is None:
        return {"not_found": True}
    if not flash_sale.owner.is_active:
        # Boutique suspendue : page neutre, sans vente ni bouton de commande.
        return {"shop_unavailable": True}

    version = get_page_version(flash_page_version_key(cleaned))
    share_link = get_or_create_flash_sale_share_link(flash_sale=flash_sale)
    from orders.services.client_confirmation import confirmation_enabled
    from products.services.crud import products_for_sale

    products = products_for_sale(flash_sale, only_active=True)
    flash_path = flash_sale_public_path(flash_sale.public_slug)
    flash_url = absolute_url(request, flash_path)
    wa = build_whatsapp_urls(
        message=build_whatsapp_message(
            headline=flash_sale.title, url=with_sale_source(flash_url, "wa")  # F12
        )
    )
    whatsapp_tracked = build_tracked_whatsapp_url(
        request,
        share_token=share_link.token,
        whatsapp_url=wa["mobile"],
        source="whatsapp",
    )

    # Numero Orange Money du grossiste (lecture seule), une requete pour la page.
    from distrib.models import ImportedProduct

    om_numbers = {
        pid: (number or "").strip()
        for pid, number in ImportedProduct.objects.filter(
            product_id__in=[p.pk for p in products]
        ).values_list("product_id", "wholesale_product__distributor__orange_money_number")
    }

    # Regle 9 : une boutique maison n'affiche aucun numero, mais un texte (donnees inchangees).
    house_shop = flash_sale.owner.is_house_shop
    contact_url = team_whatsapp_url() if house_shop else ""

    product_links: list[dict[str, Any]] = []
    for product in products:
        urls = build_order_share_urls(request, flash_sale=flash_sale, product=product)
        product_wa = build_whatsapp_urls(message=urls["whatsapp_message"])
        product_links.append(
            {
                "product": product,
                "orange_money_number": "" if house_shop else om_numbers.get(product.pk) or "",
                # SPEC_06 F3.2 (decision du 06/12) : boutique independante, seulement si la
                # vendeuse a saisi un numero de paiement ; jamais le numero de connexion.
                "payment_phone": (
                    ""
                    if house_shop or product.pk in om_numbers
                    else (flash_sale.owner.payment_phone or "")
                ),
                "order_url": urls["order_url"],
                "whatsapp_url": build_tracked_whatsapp_url(
                    request,
                    share_token=urls["share_token"],
                    whatsapp_url=product_wa["mobile"],
                    source="whatsapp",
                ),
                "whatsapp_mobile_url": product_wa["mobile"],
                "whatsapp_desktop_url": product_wa["desktop"],
                "share_token": urls["share_token"],
            }
        )

    is_live = flash_sale.is_live()
    page_state = _flash_sale_page_state(flash_sale, is_live=is_live)
    teasers_list = [
        t.strip() for t in (flash_sale.teasers or "").splitlines() if t.strip()
    ]
    open_ts_ms = int(flash_sale.start_time.timestamp() * 1000)
    ended = _ended_sale_context(flash_sale) if page_state == "ended" else {}
    # Preuve sociale (Phase 10.1) : rendu initial, puis mise a jour par
    # static/js/hf-live-pulse.js. Pouls mis en cache 5 s (live_pulse) : pas de
    # requete supplementaire par visiteur. Volontairement hors ETag -- un 304
    # un peu ancien est corrige par le premier appel au pouls (1,5 s).
    social_proof = {}
    if page_state in ("live", "waiting"):
        from analytics.services.live_pulse import get_live_pulse, social_proof_lines

        social_proof = social_proof_lines(get_live_pulse(flash_sale))
    next_sale = ended.get("next_sale")
    line = product_line(flash_sale.pk)
    etag = compute_page_etag(
        slug=cleaned,
        version=version,
        extra=f"{page_state}:{len(products)}:"
        + (f"{next_sale.pk}@{next_sale.start_time:%Y%m%d%H%M}" if next_sale else "-")
        + (f":{ended['ended_stats']['items_sold']}" if ended else "")
        # F-237 : un numero de paiement change doit toujours changer l'ETag.
        + ":" + "|".join(r["orange_money_number"] or r["payment_phone"] for r in product_links)
        + (f":maison:{contact_url}" if house_shop else "")
        + (f":{flash_sale.title}/{line}" if headlines_enabled() else ""),
    )

    return {
        "not_found": False,
        "flash_sale": flash_sale,
        "product_line": line,
        "seller_name": _seller_display_name(flash_sale.owner),
        "seller_slug": flash_sale.owner.public_slug,
        "seller_id": flash_sale.owner_id,
        "shop_orders": public_order_count(flash_sale.owner_id),
        "is_live": is_live,
        "client_confirmation_enabled": confirmation_enabled(),
        "house_payment_text": HOUSE_PAYMENT_TEXT if house_shop else "",
        "house_seller_text": HOUSE_SELLER_TEXT if house_shop else "",
        "team_whatsapp_url": contact_url,
        "page_state": page_state,
        "social_proof": social_proof,
        "open_ts_ms": open_ts_ms,
        "teasers_list": teasers_list,
        "product_count": len(products),
        # Vente vide (vente assistee) : aucun bouton de partage (spec § 7.6).
        "share_allowed": bool(products) or not assisted_sale_enabled(),
        "products": products,
        "product_links": product_links,
        "flash_sale_url": flash_url,
        "seller_url": absolute_url(
            request, seller_public_path(flash_sale.owner.public_slug)
        ),
        "whatsapp_url": whatsapp_tracked,
        "whatsapp_mobile_url": wa["mobile"],
        "whatsapp_desktop_url": wa["desktop"],
        "share_link": share_link,
        "share_token": share_link.token,
        "page_etag": etag,
        "page_version": version,
        **ended,
    }


def build_referral_loop_context(
    request: HttpRequest,
    *,
    flash_sale_id: int,
    product_id: int,
    order_id: int | None = None,
) -> dict[str, Any]:
    flash_sale = (
        FlashSale.objects.filter(pk=flash_sale_id)
        .select_related("owner__user")
        .first()
    )
    if flash_sale is None:
        return {"available": False}

    from products.services.crud import products_for_sale

    product = next(
        (p for p in products_for_sale(flash_sale, only_active=False) if p.pk == product_id),
        None,
    )
    if product is None:
        return {"available": False}

    share = build_order_share_urls(request, flash_sale=flash_sale, product=product)
    now = timezone.now()
    # Des données simples : ce contexte part tel quel dans le JSON de la commande.
    # `live_now_q` : uniquement les ventes encore commandables (ni fermées ni annulées).
    other_sales = [
        {
            "title": sale.title,
            "url": absolute_url(request, flash_sale_public_path(sale.public_slug)),
        }
        for sale in FlashSale.objects.filter(
            live_now_q(now), listable_sales_q(), owner_id=flash_sale.owner_id
        )
        .exclude(pk=flash_sale.pk)
        .only("title", "public_slug")
        .order_by("-start_time")[:6]
    ]

    invite_wa = build_whatsapp_urls(
        message=build_whatsapp_message(
            headline=f"Je viens de commander sur HayaFlash — {product.name} !",
            url=with_sale_source(share["order_url"], "wa"),  # F12
        )
    )
    product_wa = build_whatsapp_urls(message=share["whatsapp_message"])

    return {
        "available": True,
        "order_id": order_id,
        "product_name": product.name,
        "flash_sale_title": flash_sale.title,
        "seller_name": _seller_display_name(flash_sale.owner),
        "seller_url": share["seller_url"],
        "order_url": share["order_url"],
        "whatsapp_url": product_wa["mobile"],
        "whatsapp_invite_url": invite_wa["mobile"],
        "share_token": share["share_token"],
        "other_sales": other_sales,
    }
