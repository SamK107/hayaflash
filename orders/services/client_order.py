from __future__ import annotations

from typing import Any

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone

from accounts.services.house_shops import HOUSE_SELLER_TEXT, team_whatsapp_url
from accounts.services.users import normalize_phone
from analytics.services.sale_source import record_order_source
from analytics.services.share_links import build_order_share_urls
from analytics.services.tracking import (
    normalize_tracking_source,
    record_conversion_for_order,
    record_page_view,
    resolve_share_link_by_token,
)
from delivery.services.validation import validate_delivery_input
from flash_sales.models import FlashSale
from flash_sales.services.ordering import assert_flash_sale_accepts_orders
from orders.models import Order
from core.services import rate_limit
from core.services.client_ip import get_client_ip
from orders.services.create_order import create_order
from products.models import FlashSaleProduct, Product

ORDER_SUBMIT_RATE_WINDOW_SECONDS = 60
# 120/min/IP (et non 30) : les operateurs mobiles maliens sont en CGNAT, une IP
# est partagee par beaucoup d'acheteurs. Aligne sur Nginx `api_orders` (120 r/min) ;
# la finesse vient de la limite par numero (settings.RATELIMIT_ORDER_PHONE).
ORDER_SUBMIT_RATE_MAX_PER_WINDOW = 120
MAX_AUDIO_BASE64_LENGTH = 2_000_000  # ~1.5 MB decoded, generous for a short voice note
VOICE_NOTE_TOO_LONG_MESSAGE = (
    "Votre message vocal est trop long. Enregistrez-en un plus court ou écrivez votre adresse."
)


class OrderRateLimited(ValidationError):
    """Trop de commandes (par IP ou par numero acheteur) -> HTTP 429, voir orders/api.py.

    La detection du 429 repose sur ce type d'exception, jamais sur le texte du
    message : celui-ci peut etre reformule librement.
    """


def enforce_public_order_rate_limit(request: HttpRequest) -> None:
    """Soft per-IP limit on order submissions (shared cache: LocMem or Redis)."""
    ip = get_client_ip(request)
    key = f"order_submit_ip:{ip}"
    try:
        n = cache.incr(key)
    except ValueError:
        cache.set(key, 1, ORDER_SUBMIT_RATE_WINDOW_SECONDS)
        n = 1
    if n > ORDER_SUBMIT_RATE_MAX_PER_WINDOW:
        raise OrderRateLimited(
            {
                "detail": (
                    "Trop de tentatives de commande depuis ce réseau. "
                    "Patientez une minute puis réessayez."
                )
            }
        )


def _as_positive_int(value: Any, field: str, *, min_value: int = 1) -> int:
    if isinstance(value, bool):
        raise ValidationError({field: "Entier invalide."})
    if isinstance(value, int):
        n = value
    elif isinstance(value, str) and value.strip().isdigit():
        n = int(value.strip())
    else:
        raise ValidationError({field: "Doit être un entier positif."})
    if n < min_value:
        raise ValidationError({field: f"Doit être au moins {min_value}."})
    return n


def _clean_audio_base64(value: Any) -> str | None:
    """Best-effort extraction: an unusable value is ignored; a too long voice note is
    refused, so the customer is told instead of losing it silently."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.startswith("data:"):
        _, _, value = value.partition(",")
    if len(value) > MAX_AUDIO_BASE64_LENGTH:
        raise ValidationError({"delivery": [VOICE_NOTE_TOO_LONG_MESSAGE]})
    if not value:
        return None
    return value


def _extract_delivery_from_public(data: dict[str, Any]) -> dict[str, Any]:
    """Map public body delivery fields (nested or legacy top-level address_text)."""
    raw = data.get("delivery")
    if isinstance(raw, dict):
        cleaned = validate_delivery_input(raw)
        cleaned["audio_base64"] = _clean_audio_base64(raw.get("audio_base64"))
        return cleaned

    legacy_address = data.get("address_text")
    if isinstance(legacy_address, str) and legacy_address.strip():
        cleaned = validate_delivery_input(
            {
                "address_text": legacy_address,
                "latitude": data.get("latitude"),
                "longitude": data.get("longitude"),
                "geo_accuracy": data.get("geo_accuracy"),
                "geo_method": data.get("geo_method") or "manual",
                "delivery_notes": data.get("delivery_notes") or "",
            }
        )
        cleaned["audio_base64"] = _clean_audio_base64(data.get("audio_base64"))
        return cleaned

    raise ValidationError({"delivery": "Ce champ est obligatoire."})


def build_create_order_payload_from_public(*, data: dict[str, Any]) -> dict[str, Any]:
    """
    Map public API / form body to ``create_order`` payload.
    Required: flash_sale_id, product_id, name, phone, quantity, client_request_id.
    """
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Le corps de la requête doit être un objet JSON."})

    missing = [
        k
        for k in (
            "flash_sale_id",
            "product_id",
            "name",
            "phone",
            "quantity",
            "client_request_id",
        )
        if k not in data
    ]
    if missing:
        raise ValidationError(
            {m: "Ce champ est obligatoire." for m in missing},
        )

    flash_sale_id = _as_positive_int(data["flash_sale_id"], "flash_sale_id")
    product_id = _as_positive_int(data["product_id"], "product_id")
    quantity = _as_positive_int(data["quantity"], "quantity")

    if not isinstance(data["name"], str) or not data["name"].strip():
        raise ValidationError({"name": "Doit être un texte non vide."})
    if not isinstance(data["phone"], str) or not data["phone"].strip():
        raise ValidationError({"phone": "Doit être un texte non vide."})
    if (
        not isinstance(data["client_request_id"], str)
        or not data["client_request_id"].strip()
    ):
        raise ValidationError({"client_request_id": "Doit être un texte non vide."})

    try:
        phone_norm = normalize_phone(data["phone"])
    except TypeError as exc:
        raise ValidationError({"phone": "Numéro de téléphone invalide."}) from exc

    flash_sale = FlashSale.objects.filter(pk=flash_sale_id).first()
    if flash_sale is None:
        raise ValidationError({"flash_sale_id": "Vente flash introuvable."})

    product = Product.objects.filter(pk=product_id).first()
    if product is None:
        raise ValidationError({"product_id": "Produit introuvable."})
    is_linked = FlashSaleProduct.objects.filter(
        flash_sale_id=flash_sale.id, product_id=product_id, is_active=True
    ).exists()
    if not is_linked:
        raise ValidationError(
            {"product_id": "Ce produit ne fait pas partie de cette vente flash."}
        )

    assert_flash_sale_accepts_orders(flash_sale)

    delivery = _extract_delivery_from_public(data)

    return {
        "flash_sale_id": flash_sale_id,
        "customer_name": data["name"].strip(),
        "customer_phone": phone_norm,
        "client_request_id": data["client_request_id"].strip()[:128],
        "items": [{"product_id": product_id, "quantity": quantity}],
        "delivery": delivery,
    }


def resolve_client_order_page(request: HttpRequest) -> dict[str, Any]:
    """
    Context for GET /order/ (flash sale + product from query string).
    """
    raw_fs = request.GET.get("flash_sale_id") or request.GET.get("flash_sale")
    raw_pr = request.GET.get("product_id") or request.GET.get("product")
    if not raw_fs or not raw_pr:
        return {
            "page_error": "Ajoutez flash_sale_id et product_id dans l’URL (ex. ?flash_sale_id=1&product_id=1).",
            "flash_sale_id": "",
            "product_id": "",
            "product_name": "",
            "flash_sale_title": "",
            "can_submit": False,
        }
    try:
        flash_sale_id = int(raw_fs)
        product_id = int(raw_pr)
    except (TypeError, ValueError):
        return {
            "page_error": "flash_sale_id et product_id doivent être des entiers valides.",
            "flash_sale_id": "",
            "product_id": "",
            "product_name": "",
            "flash_sale_title": "",
            "can_submit": False,
        }

    flash_sale = (
        FlashSale.objects.filter(pk=flash_sale_id).select_related("owner__user").first()
    )
    product = (
        Product.objects.filter(pk=product_id).prefetch_related("media").first()
    )
    if flash_sale is None or product is None:
        return {
            "page_error": "Vente flash ou produit introuvable.",
            "flash_sale_id": str(flash_sale_id),
            "product_id": str(product_id),
            "product_name": "",
            "flash_sale_title": "",
            "can_submit": False,
        }
    link = FlashSaleProduct.objects.filter(
        flash_sale_id=flash_sale.id, product_id=product.id, is_active=True
    ).first()
    if link is None:
        return {
            "page_error": "Ce produit n’appartient pas à cette vente flash.",
            "flash_sale_id": str(flash_sale_id),
            "product_id": str(product_id),
            "product_name": product.name,
            "flash_sale_title": flash_sale.title,
            "can_submit": False,
        }

    # Prix de CETTE vente (promo) affiche et utilise par le formulaire : c'est
    # celui que create_order facture. Le prix catalogue sert au prix barre.
    from products.services.crud import apply_sale_price

    apply_sale_price(product, link)

    try:
        assert_flash_sale_accepts_orders(flash_sale)
        can_submit = True
        page_error = ""
    except ValidationError as exc:
        can_submit = False
        msgs = getattr(exc, "message_dict", None) or {}
        flat = []
        for v in msgs.values():
            if isinstance(v, list):
                flat.extend(v)
            else:
                flat.append(str(v))
        page_error = (
            flat[0] if flat else "La vente n’accepte pas les commandes pour le moment."
        )

    # Etat du bouton « Commander » de la visionneuse de photos (hf-gallery.js).
    if flash_sale.end_time <= timezone.now():
        cta_state = "ended"
    elif product.stock_available <= 0:
        cta_state = "soldout"
    elif can_submit:
        cta_state = "order"
    else:
        # Vente fermee avant l'heure, ou pas encore ouverte.
        cta_state = "ended" if flash_sale.start_time <= timezone.now() else "closed"

    house_shop = flash_sale.owner.is_house_shop

    return {
        "house_seller_text": HOUSE_SELLER_TEXT if house_shop else "",
        "team_whatsapp_url": team_whatsapp_url() if house_shop else "",
        "cta_state": cta_state,
        "page_error": page_error,
        "flash_sale_id": str(flash_sale_id),
        "product_id": str(product_id),
        "product_name": product.name,
        "flash_sale_title": flash_sale.title,
        "can_submit": can_submit,
        "share_ref": _resolve_share_ref(request),
        "tracking_source": normalize_tracking_source(request.GET.get("src")),
        "share_urls": build_order_share_urls(
            request,
            flash_sale=flash_sale,
            product=product,
        ),
        "seller_slug": flash_sale.owner.public_slug,
        "flash_sale_slug": flash_sale.public_slug,
        # Objets complets pour le template Tailwind
        "product": product,
        "flash_sale": flash_sale,
        # Endpoint JSON reellement appele par le formulaire (voir Phase 10.0 :
        # le <form method="POST"> seul pointait vers cette meme page, qui est
        # en @require_GET -> 405 systematique, aucune commande n'aboutissait).
        "api_orders_url": reverse("api-v1-orders"),
    }


def _resolve_share_ref(request: HttpRequest) -> str:
    raw = (request.GET.get("ref") or "").strip().lower()
    if not raw:
        return ""
    link = resolve_share_link_by_token(raw)
    if link is None:
        return ""
    record_page_view(
        request,
        share_link=link,
        source=normalize_tracking_source(request.GET.get("src")),
    )
    return link.token


def _refuse_if_phone_blocked(payload: dict[str, Any]) -> None:
    """F-59 / D2 : numero bloque apres des commandes non honorees (message neutre)."""
    from orders.services.unhonored import PHONE_BLOCKED_MESSAGE, is_phone_blocked

    seller_id = (
        FlashSale.objects.filter(pk=payload["flash_sale_id"])
        .values_list("owner_id", flat=True)
        .first()
    )
    if is_phone_blocked(payload["customer_phone"], seller_id):
        raise ValidationError({"detail": [PHONE_BLOCKED_MESSAGE]})


def submit_public_order_api(
    request: HttpRequest, data: dict[str, Any]
) -> tuple[Order, bool]:
    """
    Validate, rate-limit, then delegate to ``create_order`` (single persistence path).
    Returns (order, created_new).
    """
    enforce_public_order_rate_limit(request)
    payload = build_create_order_payload_from_public(data=data)
    created_new = not Order.service_objects.filter(
        client_request_id=payload["client_request_id"]
    ).exists()
    # Par numero acheteur, et seulement pour une NOUVELLE commande : un rejeu
    # idempotent (meme client_request_id) ne consomme pas le quota.
    if created_new:
        _refuse_if_phone_blocked(payload)
    if created_new and rate_limit.order_phone_limited(payload["customer_phone"]):
        raise OrderRateLimited({"detail": [rate_limit.ORDER_RATE_LIMIT_MESSAGE]})
    order = create_order(payload)
    if created_new:
        share_token = data.get("share_ref") or data.get("ref")
        source = normalize_tracking_source(data.get("src"))
        record_conversion_for_order(
            request,
            share_token=str(share_token) if share_token else None,
            order=order,
            source=source,
        )
        # F12 : source declaree dans le lien (best-effort, ne bloque jamais).
        record_order_source(order, data.get("s"))
    return order, created_new
