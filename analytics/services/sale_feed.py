"""Fil de vente : messages courts et 100 % reels pour une vente en cours.

Interroge par ``static/js/hf-sale-feed.js`` (GET /f/<slug>/feed/) toutes les
20 s. Regles :
- rien d'invente : chaque message vient du catalogue, du stock, du prix de la
  vente ou du total des commandes non annulees ;
- aucune donnee d'acheteuse (un total agrege a partir de ``MIN_ORDERS``, et pour
  les commandes recentes le seul nom du produit et l'anciennete) ;
- aucun numero de telephone, y compris saisi par la vendeuse dans un nom.

Seuls les messages sont mis en cache (``FEED_CACHE_SECONDS``) ; l'etat de la
vente et le temps restant sont recalcules a chaque requete.
"""

from __future__ import annotations

import re
from datetime import timedelta
from itertools import zip_longest
from typing import Any

from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.countries import COUNTRIES
from core.templatetags.hf_filters import thousands
from flash_sales.services.ordering import is_orderable_now

FEED_CACHE_SECONDS = 12
LOW_STOCK_MAX = 3
MIN_ORDERS = 3
MAX_COLORS = 4
MAX_MESSAGES = 30
RECENT_ORDERS_MINUTES = 10
RECENT_ORDERS_MAX = 5
NAME_MAX_LENGTH = 60
COLOR_TYPES = ("couleur", "couleurs", "coloris", "color")
# Le texte du temps restant est complet des le serveur : un ancien script garde en
# cache par le navigateur l'affiche tel quel, sans marqueur a remplacer.
TIME_TEMPLATE = "Il te reste {time} pour commander"
TIME_TITLE = "{time} restantes"  # plus d'une heure
TIME_TITLE_SHORT = "Plus que {time}"  # une heure ou moins
TIME_DETAIL = "pour commander"

# Huit chiffres ou plus, meme separes par des espaces ou de la ponctuation : un
# numero tape dans un nom de produit ou de boutique. Volontairement large (mieux
# vaut perdre un long nombre qu'afficher un numero).
_PHONE_RE = re.compile(r"(?:\+|\()?\d(?:[\s.\-_/()·*,]*\d){7,}")


def strip_phone_numbers(text: str) -> str:
    return " ".join(_PHONE_RE.sub(" ", text or "").split())


def _clean_name(text: str, fallback: str) -> str:
    cleaned = strip_phone_numbers(text)
    if len(cleaned) > NAME_MAX_LENGTH:
        cleaned = cleaned[: NAME_MAX_LENGTH - 1].rstrip() + "…"
    return cleaned or fallback


def _message(
    kind: str, key: Any, text: str, title: str, detail: str, image: str = ""
) -> dict[str, str]:
    """``text`` : la phrase entiere ; ``title``/``detail`` : les deux lignes de la pastille."""
    return {
        "id": f"{kind}-{key}",
        "kind": kind,
        "text": text,
        "title": title,
        "detail": detail,
        "image": image,
    }


def _photo_url(product) -> str:
    photo = product.primary_image
    return photo.file.url if photo and photo.file else ""


def _colors_by_product(product_ids: list[int]) -> dict[int, list[str]]:
    """Couleurs reellement en stock (variantes de type couleur, stock > 0)."""
    from products.models import ProductVariant

    is_color = Q()
    for name in COLOR_TYPES:
        is_color |= Q(type__iexact=name)
    colors: dict[int, list[str]] = {}
    rows = (
        ProductVariant.objects.filter(is_color, product_id__in=product_ids, stock__gt=0)
        .order_by("pk")
        .values_list("product_id", "value")
    )
    for product_id, value in rows:
        cleaned = strip_phone_numbers(value)[:30]
        if cleaned and cleaned not in colors.setdefault(product_id, []):
            colors[product_id].append(cleaned)
    return colors


def _build_messages(flash_sale) -> tuple[list[dict[str, str]], bool]:
    """Retourne ``(messages, au_moins_un_produit_disponible)``."""
    from orders.models import Order, OrderStatus
    from products.services.crud import products_for_sale

    available = [
        p for p in products_for_sale(flash_sale, only_active=True) if p.stock_available > 0
    ]
    colors = _colors_by_product([p.pk for p in available])

    stock, promo, product = [], [], []
    for item in available:
        name = _clean_name(item.name, "un article")
        image = _photo_url(item)
        if item.stock_available <= LOW_STOCK_MAX:
            left = f"Plus que {item.stock_available}"
            stock.append(
                _message("stock", item.pk, f"{left} en stock : {name}", left, name, image)
            )
        # promo_discount : None sans vraie promo ou si HAYAFLASH_PROMO_DISPLAY est coupe.
        if item.promo_discount:
            promo.append(
                _message(
                    "promo",
                    item.pk,
                    f"Prix promo : {name} à {thousands(item.price)} FCFA "
                    f"au lieu de {thousands(item.catalog_price)} FCFA",
                    f"{thousands(item.price)} FCFA · −{item.promo_discount} %",
                    name,
                    image,
                )
            )
        values = colors.get(item.pk)
        if values:
            listed = ", ".join(values[:MAX_COLORS])
            more = " et plus" if len(values) > MAX_COLORS else ""
            text = f"{name} disponible en {listed}{more}"
            title = f"En {listed}{more}"
        else:
            text = f"Disponible : {name}"
            title = "Disponible"
        product.append(_message("product", item.pk, text, title, name, image))

    orders = []
    total = (
        Order.objects.filter(flash_sale=flash_sale)
        .exclude(status=OrderStatus.CANCELLED)
        .count()
    )
    if total >= MIN_ORDERS:
        orders.append(
            _message(
                "orders",
                "total",
                f"{total} commandes déjà passées sur cette vente",
                f"{total} commandes",
                "sur cette vente",
            )
        )

    # Alternance des genres : deux messages voisins ne disent pas la meme chose.
    mixed = [m for row in zip_longest(orders, stock, promo, product) for m in row if m]
    return mixed[:MAX_MESSAGES], bool(available)


def _recent_orders(flash_sale) -> list[dict[str, Any]]:
    """Commandes non annulees des dernieres minutes, la plus ancienne d'abord."""
    from orders.models import Order, OrderStatus

    since = timezone.now() - timedelta(minutes=RECENT_ORDERS_MINUTES)
    orders = (
        Order.objects.filter(flash_sale=flash_sale, created_at__gte=since)
        .exclude(status=OrderStatus.CANCELLED)
        .order_by("-created_at")
        .prefetch_related("items__product")[:RECENT_ORDERS_MAX]
    )
    recent = []
    for order in reversed(list(orders)):
        items = list(order.items.all())
        if items:
            product = items[0].product
            recent.append(
                {
                    # Jamais le numero de commande : il trahirait le volume des ventes.
                    "id": salted_hmac("hf.sale_feed.order", str(order.pk)).hexdigest()[:12],
                    "at": order.created_at,
                    "detail": _clean_name(product.name, "un article"),
                    "image": _photo_url(product),
                }
            )
    return recent


def _order_event(order: dict[str, Any]) -> dict[str, str]:
    minutes = int((timezone.now() - order["at"]).total_seconds() // 60)
    title = f"Commande il y a {minutes} min" if minutes >= 1 else "Commande à l'instant"
    key = f"order-{order['id']}"
    return {
        "id": key,
        "kind": "order",
        "text": key,
        "title": title,
        "detail": order["detail"],
        "image": order["image"],
    }


def _cached_content(flash_sale) -> dict[str, Any]:
    key = f"hf:salefeed:{flash_sale.pk}"
    content = cache.get(key)
    if content is None:
        messages, has_stock = _build_messages(flash_sale)
        owner = flash_sale.owner
        content = {
            "messages": messages,
            "recent": _recent_orders(flash_sale),
            "has_stock": has_stock,
            "shop_name": _clean_name(
                owner.business_name or owner.user.display_name, "cette boutique"
            ),
        }
        cache.set(key, content, timeout=FEED_CACHE_SECONDS)
    return content


def _duration(minutes: int) -> str:
    """100 -> « 1 h 40 » ; 35 -> « 35 min »."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02d}" if rest else f"{hours} h"


def get_sale_feed(flash_sale) -> dict[str, Any]:
    """``flash_sale`` : instance FlashSale avec ``owner__user`` deja charge."""
    # Meme regle que la prise de commande : statut commandable ET fenetre horaire.
    if not is_orderable_now(flash_sale):
        return {"state": "closed", "seconds_left": 0, "messages": [], "events": []}
    content = _cached_content(flash_sale)
    seconds_left = max(0, int((flash_sale.end_time - timezone.now()).total_seconds()))
    minutes = seconds_left // 60
    time = _duration(minutes)
    title = TIME_TITLE if minutes > 60 else TIME_TITLE_SHORT
    return {
        "state": "live",
        "seconds_left": seconds_left,
        "time_template": TIME_TEMPLATE.format(time=time) if content["has_stock"] and minutes else "",
        "time_title": title.format(time=time),
        "time_detail": TIME_DETAIL,
        "messages": content["messages"],
        "events": [_order_event(order) for order in content["recent"]],
        "shop_name": content["shop_name"],
        "shop_key": flash_sale.owner.public_slug,
        # Pour masquer cote navigateur un numero saisi avec indicatif (+223...).
        "countries": [
            {"code": c.calling_code, "length": c.national_length} for c in COUNTRIES
        ],
    }
