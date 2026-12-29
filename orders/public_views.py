"""Page publique /c/<jeton>/ : la cliente confirme ou annule sa commande (SPEC_06 F1).

Aucune donnee personnelle de la cliente a l'ecran (R-C5) : ni nom, ni telephone, ni adresse.
La zone affichee est celle que la boutique declare livrer.
"""

from __future__ import annotations

from functools import wraps

from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from accounts.services.house_shops import HOUSE_PAYMENT_TEXT, HOUSE_SELLER_TEXT, team_whatsapp_url
from core.services import rate_limit
from distrib.services.phones import display_phone
from flash_sales.services.ordering import is_orderable_now
from orders.models import Order, OrderStatus
from orders.services import client_confirmation as service

RATE_LIMIT_MESSAGE = "Trop de tentatives. Réessayez dans quelques minutes."
OWN_SHOP_MESSAGE = "Boutique suspendue : consultation seule."


def _public(view):
    """404 si la fonction est coupee, limite par IP, jamais mis en cache ni indexe."""

    @wraps(view)
    def wrapped(request, token: str):
        if not service.confirmation_enabled():
            raise Http404
        if rate_limit.confirmation_ip_limited(request):
            response = HttpResponse(RATE_LIMIT_MESSAGE, status=429, content_type="text/plain; charset=utf-8")
        else:
            response = view(request, _order(token))
        response["Cache-Control"] = "private, no-store"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    return wrapped


def _order(token: str) -> Order:
    order = (
        Order.service_objects.select_related("flash_sale__owner__user", "delivery")
        .prefetch_related("items__product__media")
        .filter(client_confirmation_token=token)
        .first()
    )
    if order is None or order.flash_sale_id is None:
        raise Http404
    return order


def _progress(order: Order) -> tuple[str, bool]:
    """Etat affiche a la cliente et « deja paye ». Vide pour une commande annulee."""
    if order.status == OrderStatus.CANCELLED:
        return "", False
    delivery = getattr(order, "delivery", None)
    if delivery and delivery.cod_collected:
        return "Commande livrée et payée. Merci !", True
    if order.status == OrderStatus.DELIVERED:
        return "Commande livrée. Le paiement reste à régler.", False
    if delivery and delivery.status == delivery.Status.FAILED:
        return "La livraison n'a pas abouti. La boutique te recontactera.", False
    return {
        OrderStatus.PENDING: "La boutique a reçu ta commande.",
        OrderStatus.CONFIRMED: "La boutique prépare ta commande.",
        OrderStatus.OUT_FOR_DELIVERY: "Ta commande est en cours de livraison.",
    }.get(order.status, ""), False


def _page(request, order: Order, *, error: str = "", status: int = 200) -> HttpResponse:
    seller = order.flash_sale.owner
    state = service.effective_state(order)
    items = [
        {
            "item": item,
            "photo": item.product.primary_image,
            "line_total": item.price_snapshot * item.quantity,
        }
        for item in order.items.all()
    ]
    progress, paid = _progress(order)
    # Regle 9 : boutique maison, aucun numero affiche (le numero fige reste sur la commande).
    number = "" if seller.is_house_shop else order.payment_phone_snapshot
    return render(
        request,
        "orders/confirmation.html",
        {
            "order": order,
            "items": items,
            "shop_name": seller.business_name or seller.user.display_name,
            "house_shop": seller.is_house_shop,
            "house_seller_text": HOUSE_SELLER_TEXT if seller.is_house_shop else "",
            "team_whatsapp_url": team_whatsapp_url() if seller.is_house_shop else "",
            "delivery_zones": seller.delivery_zones,
            "payment_phone": display_phone(number) if number else "",
            "house_payment_text": HOUSE_PAYMENT_TEXT if seller.is_house_shop else "",
            "cancelled": order.status == OrderStatus.CANCELLED,
            "confirmed": order.client_confirmation == Order.ClientConfirmation.CONFIRMED,
            "expired": state == Order.ClientConfirmation.EXPIRED,
            "can_confirm": service.can_confirm(order),
            "can_decline": service.can_decline(order),
            "progress": progress,
            "paid": paid,
            "shop_slug": seller.public_slug,
            # Vente encore ouverte : la cliente y retourne directement pour continuer ses achats.
            "sale_url": (
                reverse("public_flash_sale", args=[order.flash_sale.public_slug])
                if is_orderable_now(order.flash_sale)
                else ""
            ),
            "error": error,
        },
        status=status,
    )


def _own_suspended_shop(request, order: Order) -> bool:
    """Une vendeuse suspendue ne contourne pas la lecture seule par le lien de sa cliente."""
    owner = order.flash_sale.owner
    return not owner.is_active and request.user.is_authenticated and request.user.pk == owner.user_id


@require_GET
@_public
def confirmation_page(request, order: Order) -> HttpResponse:
    return _page(request, order)


@require_POST
@_public
def confirm(request, order: Order) -> HttpResponse:
    if _own_suspended_shop(request, order):
        return HttpResponseForbidden(OWN_SHOP_MESSAGE)
    service.confirm_by_client(order.pk)
    return redirect("order_confirmation", order.client_confirmation_token)


@require_POST
@_public
def decline(request, order: Order) -> HttpResponse:
    if _own_suspended_shop(request, order):
        return HttpResponseForbidden(OWN_SHOP_MESSAGE)
    try:
        service.decline_by_client(order.pk)
    except ValidationError as exc:
        order = _order(order.client_confirmation_token)
        return _page(request, order, error=" ".join(exc.messages), status=409)
    return redirect("order_confirmation", order.client_confirmation_token)
