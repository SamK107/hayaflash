from __future__ import annotations

import csv
import time
from collections.abc import Callable

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET, require_POST

from accounts.access import redirect_without_seller_profile
from accounts.models import SellerProfile
from orders.services.client_confirmation import confirmation_enabled
from orders.services.client_order import resolve_client_order_page
from orders.services.dashboard import (
    advance_order_status,
    as_read_only_order_row,
    cancel_order_by_seller,
    count_dashboard_orders,
    get_dashboard_kpis_cached,
    _seller_orders_queryset,
    get_order_row_context,
    list_dashboard_order_rows,
    list_owned_flash_sales,
    resolve_owned_flash_sale,
)

PARTIAL_MIN_INTERVAL_SECONDS = 3.0


@require_GET
def client_order_page(request):
    """Public quick-order page."""
    context = resolve_client_order_page(request)
    context["client_confirmation_enabled"] = confirmation_enabled()
    return render(request, "orders/client_order.html", context)


def _require_seller(user):
    if not user.is_authenticated:
        return False
    return SellerProfile.objects.filter(user=user, is_active=True).exists()


def _has_shop(user) -> bool:
    """Boutique active ou suspendue : consultation de ses commandes."""
    return user.is_authenticated and SellerProfile.objects.filter(user=user).exists()


def _is_read_only(user) -> bool:
    return not user.seller_profile.is_active


def _rate_limited_partial_html(
    request,
    *,
    slot: str,
    build_html: Callable[[], str],
) -> HttpResponse:
    uid = request.user.pk
    now = time.time()
    tkey = f"dash:{uid}:t:{slot}"
    hkey = f"dash:{uid}:h:{slot}"
    last = cache.get(tkey)
    if last is not None and (now - float(last)) < PARTIAL_MIN_INTERVAL_SECONDS:
        cached = cache.get(hkey)
        if isinstance(cached, str) and cached:
            return HttpResponse(cached, content_type="text/html; charset=utf-8")
    html = build_html()
    cache.set(tkey, now, 30)
    cache.set(hkey, html, 30)
    return HttpResponse(html, content_type="text/html; charset=utf-8")


def _follow_up_requested(request) -> bool:
    """Filtre « A relancer » (SPEC_06) ; ignore quand la fonction est coupee."""
    return confirmation_enabled() and request.GET.get("relance") == "1"


def _dashboard_rows(request, scope_id):
    user = request.user
    rows = list_dashboard_order_rows(
        user,
        flash_sale_id=scope_id,
        follow_up=_follow_up_requested(request),
        absolute_url=request.build_absolute_uri,
    )
    if _is_read_only(user):
        return [as_read_only_order_row(row) for row in rows]
    return rows


@login_required
def seller_dashboard(request):
    if not _has_shop(request.user):
        return redirect_without_seller_profile(request)
    from flash_sales.models import FlashSale
    from flash_sales.services.ordering import live_now_q, seller_upcoming_q

    seller = request.user.seller_profile
    # Filtre « une vente » : 404 si elle n'est pas au vendeur (jamais de fuite).
    current_sale = resolve_owned_flash_sale(
        request.user, request.GET.get("flash_sale_id")
    )
    live_qs = FlashSale.objects.filter(live_now_q(), owner=seller)
    if current_sale is not None:
        live_sale = live_qs.filter(pk=current_sale.pk).first()
        actions_sale = live_sale
    else:
        # Par l'heure (CLAUDE.md point 15), comme la prise de commande.
        live_sale = live_qs.order_by("-start_time").first()
        # Fermer « la » vente n'a de sens que s'il n'y en a qu'une en cours.
        actions_sale = live_sale if live_qs.count() == 1 else None
    next_sale = None
    if not live_sale and current_sale is None:
        next_sale = (
            FlashSale.objects.filter(seller_upcoming_q(), owner=seller)
            .order_by("start_time")
            .first()
        )
    scope_id = current_sale.pk if current_sale else None
    if _is_read_only(request.user):
        actions_sale = None
    follow_up = _follow_up_requested(request)
    query = [f"flash_sale_id={scope_id}"] if scope_id else []
    if follow_up:
        query.append("relance=1")
    return render(
        request,
        "orders/dashboard.html",
        {
            "live_sale": live_sale,
            "actions_sale": actions_sale,
            "next_sale": next_sale,
            "current_flash_sale": current_sale,
            "current_flash_sale_id": scope_id,
            "flash_sale_choices": list_owned_flash_sales(request.user),
            "kpis": get_dashboard_kpis_cached(request.user, scope_id),
            "order_rows": _dashboard_rows(request, scope_id),
            "orders_total": count_dashboard_orders(request.user, scope_id, follow_up=follow_up),
            "filter_query": f"?{'&'.join(query)}" if query else "",
            "client_confirmation_enabled": confirmation_enabled(),
            "follow_up": follow_up,
            "follow_up_count": count_dashboard_orders(request.user, scope_id, follow_up=True)
            if confirmation_enabled()
            else 0,
        },
    )


@login_required
def seller_dashboard_kpi_partial(request):
    if not _has_shop(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    sale = resolve_owned_flash_sale(request.user, request.GET.get("flash_sale_id"))
    scope_id = sale.pk if sale else None

    def build() -> str:
        return render_to_string(
            "orders/partials/kpi.html",
            {"kpis": get_dashboard_kpis_cached(request.user, scope_id)},
            request=request,
        )

    return _rate_limited_partial_html(
        request, slot=f"kpi:{scope_id or 'all'}", build_html=build
    )


@login_required
def seller_dashboard_orders_partial(request):
    if not _has_shop(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    sale = resolve_owned_flash_sale(request.user, request.GET.get("flash_sale_id"))
    scope_id = sale.pk if sale else None
    follow_up = _follow_up_requested(request)

    def build() -> str:
        return render_to_string(
            "orders/partials/orders_list.html",
            {
                "order_rows": _dashboard_rows(request, scope_id),
                "orders_total": count_dashboard_orders(request.user, scope_id, follow_up=follow_up),
                "current_flash_sale_id": scope_id,
                "follow_up": follow_up,
            },
            request=request,
        )

    slot = f"orders:{scope_id or 'all'}{':relance' if follow_up else ''}"
    return _rate_limited_partial_html(request, slot=slot, build_html=build)


@login_required
@require_GET
def export_orders_csv(request, pk: int):
    """GET /seller/flash-sales/<pk>/export.csv — téléchargement CSV commandes."""
    if not _has_shop(request.user):
        return redirect_without_seller_profile(request)

    from flash_sales.models import FlashSale
    from orders.models import Order

    seller = request.user.seller_profile
    flash_sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    orders = (
        Order.service_objects.filter(flash_sale=flash_sale)
        .prefetch_related("items")
        .order_by("created_at")
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = (
        f'attachment; filename="commandes-{flash_sale.public_slug}.csv"'
    )

    writer = csv.writer(response)
    writer.writerow(
        ["#", "Client", "Téléphone", "Produits", "Total FCFA", "Statut", "Heure"]
    )
    for order in orders:
        produits = " | ".join(
            f"{item.product_name_snapshot} x{item.quantity}"
            for item in order.items.all()
        )
        writer.writerow(
            [
                order.pk,
                order.customer_name or "",
                order.customer_phone or "",
                produits,
                int(order.total_amount),
                order.get_status_display(),
                order.created_at.strftime("%H:%M"),
            ]
        )

    return response


@login_required
@require_POST
def seller_order_advance_status(request, order_id: int):
    if not _require_seller(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    try:
        advance_order_status(user=request.user, order_id=order_id)
    except PermissionDenied as exc:
        # Étapes de livraison : refusées ici, à faire sur la page Livraison.
        return HttpResponseForbidden(str(exc) or "Action non autorisée.")
    except ValidationError as exc:
        msg = "; ".join(getattr(exc, "messages", [])) or str(exc)
        return HttpResponse(msg, status=400)

    return _order_row_response(request, order_id)


def _order_row_response(request, order_id: int):
    row = get_order_row_context(request.user, order_id, absolute_url=request.build_absolute_uri)
    if row is None:
        return HttpResponseForbidden("Commande introuvable.")
    html = render_to_string(
        "orders/partials/order_row.html",
        {"row": row},
        request=request,
    )
    return HttpResponse(html, content_type="text/html; charset=utf-8")


@login_required
@require_POST
def seller_order_cancel(request, order_id: int):
    """POST .../orders/<id>/cancel/ — annule une commande avant sa mise en livraison."""
    if not _require_seller(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    try:
        cancel_order_by_seller(user=request.user, order_id=order_id)
    except PermissionDenied as exc:
        return HttpResponseForbidden(str(exc) or "Action non autorisée.")
    except ValidationError as exc:
        msg = "; ".join(getattr(exc, "messages", [])) or str(exc)
        return HttpResponse(msg, status=400)
    return _order_row_response(request, order_id)


@login_required
@require_POST
def bulk_confirm_orders(request):
    """POST /seller/orders/bulk-confirm/ — confirme plusieurs commandes en attente."""
    if not _require_seller(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")

    order_ids = request.POST.getlist("order_ids")
    if not order_ids:
        return HttpResponse("Aucune commande sélectionnée.", status=400)

    from orders.models import Order, OrderStatus

    seller = request.user.seller_profile
    ids = Order.service_objects.filter(
        pk__in=order_ids, flash_sale__owner=seller, status=OrderStatus.PENDING
    ).values_list("pk", flat=True)
    updated = 0
    for pk in list(ids):
        try:
            # Même service que la page Livraison (une seule règle de statuts).
            advance_order_status(user=request.user, order_id=pk)
            updated += 1
        except (PermissionDenied, ValidationError):
            continue

    try:
        from core.models import audit

        audit(
            "orders.bulk_confirmed",
            entity_type="Order",
            entity_id=0,
            request=request,
            count=updated,
            order_ids=[int(i) for i in order_ids],
        )
    except Exception:
        pass

    return HttpResponse(
        f"{updated} commande(s) confirmée(s).",
        content_type="text/plain; charset=utf-8",
    )


@login_required
@require_POST
def bulk_mark_delivered(request):
    """Refusé : « Livré et payé » se fait sur la page Livraison, une commande à la fois.

    L'ancienne version passait les commandes en « livré » sans toucher à la fiche
    de livraison (statuts divergents, encaissement jamais enregistré).
    """
    if not _require_seller(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    from delivery.services.delivery import LATER_STEPS_MESSAGE

    return HttpResponseForbidden(LATER_STEPS_MESSAGE)


@login_required
@require_POST
def seller_unblock_phone(request, order_id: int):
    """POST /orders/seller/dashboard/orders/<id>/unblock-phone/ — F-59 / D2.

    La vendeuse debloque, pour SA boutique, le numero de cette commande (bloque
    apres des livraisons refusees ou injoignables). Seuls les echecs posterieurs
    comptent ensuite.
    """
    if not _require_seller(request.user):
        return HttpResponseForbidden("Profil vendeur requis.")
    order = _seller_orders_queryset(request.user).filter(pk=order_id).first()
    if order is None:
        return HttpResponseForbidden("Commande introuvable.")

    from core.models import audit
    from orders.services.unhonored import unblock_phone

    unblock_phone(
        order.customer_phone, by_user=request.user, seller=request.user.seller_profile
    )
    audit(
        "order.phone_unblocked",
        entity_type="Order",
        entity_id=order.pk,
        request=request,
    )
    row = get_order_row_context(request.user, order_id, absolute_url=request.build_absolute_uri)
    html = render_to_string(
        "orders/partials/order_row.html", {"row": row}, request=request
    )
    return HttpResponse(html, content_type="text/html; charset=utf-8")
