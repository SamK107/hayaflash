"""Views pour la gestion des ventes flash (vendeur authentifie)."""

from __future__ import annotations

from contextlib import nullcontext

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.access import seller_required
from analytics.services.sale_source import with_sale_source
from core.choices import SaleCategory
from core.context_processors import request_pwa_install_invite

from .forms import FlashSaleForm
from .forms_assisted import TITLE_MAX_LENGTH, AssistedSaleForm
from .models import FlashSale, FlashSaleStatus, SaleInterest
from .services.notify_interests import (
    build_notify_context,
    build_notify_row,
    mark_contacted,
)
from .services.assisted import last_sale_with_products
from .services.description import assisted_sale_enabled, resolve_edited_description
from .services.headlines import (
    headlines_enabled,
    record_typed_title,
    replacement_notice,
    turn_headline,
)
from .services.phrases import moment_for, proposal_index
from .services.product_line import product_line
from .services.sale_products import is_empty_sale, listable_sales_q
from .services.ordering import (
    live_now_q,
    seller_done_q,
    seller_processing_q,
    seller_upcoming_q,
)
from .services.crud import (
    can_seller_create_sale,
    clone_flash_sale,
    create_flash_sale,
    save_sale_audio,
    update_flash_sale,
)
from subscriptions.models import Plan
from subscriptions.services.limits import get_or_create_subscription, get_sale_quota
from subscriptions.services.plans import get_features, get_official_price, plan_offers


def _get_seller(request):
    return request.user.seller_profile


@seller_required
def flash_sale_list_view(request):
    seller = _get_seller(request)
    sales = FlashSale.objects.filter(owner=seller).select_related("owner")
    # Onglets calcules par l'heure, pas par le statut brut (voir
    # services.ordering, section "Espace vendeur").
    now = timezone.now()
    sales_scheduled = sales.filter(seller_upcoming_q(now)).order_by("start_time")
    sales_live = sales.filter(live_now_q(now)).order_by("end_time")
    sales_closed = sales.filter(seller_processing_q(now)).order_by("-end_time")
    sales_done = sales.filter(seller_done_q()).order_by("-end_time")
    quota = get_sale_quota(seller)
    ctx = {
        "sales_scheduled": sales_scheduled,
        "sales_live": sales_live,
        "sales_closed": sales_closed,
        "sales_done": sales_done,
        "quota": quota,
        "tab_list": [
            ("scheduled", "Programmées", sales_scheduled.count()),
            ("live", "En cours", sales_live.count()),
            ("closed", "Traitement", sales_closed.count()),
            ("done", "Terminées", sales_done.count()),
        ],
        # Modale d'upgrade : prix et fonctionnalites depuis PlanConfig.
        "plan_offers": plan_offers(get_or_create_subscription(seller)),
    }
    # Onglet ouvert par defaut : "En cours" s'il y a une vente live.
    ctx["default_tab"] = "live" if ctx["tab_list"][1][2] else "scheduled"
    return render(request, "flash_sales/list.html", ctx)


def _error_text(exc: Exception) -> str:
    """Message lisible : un ValidationError s'affiche sans ses crochets Python."""
    from django.core.exceptions import ValidationError

    if isinstance(exc, ValidationError):
        return " ".join(exc.messages)
    return str(exc)


@seller_required
def flash_sale_create_view(request):
    seller = _get_seller(request)
    can_create, reason = can_seller_create_sale(seller)
    if not can_create:
        # Render paywall instead of just showing error + redirect
        quota = get_sale_quota(seller)
        sub = get_or_create_subscription(seller)

        # Build plan options with pricing and features
        plans = []
        for plan_key in [Plan.FREE, Plan.MEDIUM, Plan.PRO]:
            plan_info = {
                "key": plan_key,
                "label": dict(Plan.choices)[plan_key],
                "price": get_official_price(plan_key),
                "features": get_features(plan_key),
                "is_current": sub.plan == plan_key and not sub.is_expired,
            }
            # Mark MEDIUM/PRO as recommended
            if plan_key == Plan.MEDIUM and not sub.is_paid:
                plan_info["recommended"] = True
            plans.append(plan_info)

        ctx = {
            "quota": quota,
            "plans": plans,
            "current_plan": sub.plan,
            "reason": reason,
        }
        return render(request, "flash_sales/quota_exceeded.html", ctx)

    if assisted_sale_enabled():
        return _assisted_create_view(request, seller)

    form = FlashSaleForm(
        request.POST or None,
        request.FILES or None,
        seller=seller,
    )
    if request.method == "POST" and form.is_valid():
        try:
            data = form.cleaned_data
            sale = create_flash_sale(
                owner=seller,
                title=data["title"],
                description=data.get("description", ""),
                start_time=data["start_time"],
                end_time=data["end_time"],
                delivery_zone=data.get("delivery_zone", ""),
                category=data.get("category", ""),
                cover_image=data.get("cover_image"),
                max_orders=data.get("max_orders"),
                teasers=data.get("teasers", ""),
            )
            audio = request.FILES.get("description_audio")
            if audio:
                save_sale_audio(sale=sale, audio_file=audio)
            messages.success(request, "Vente créée avec succès !")
            # Bandeau "Installez votre espace vendeur" sur la page suivante (1re
            # vente ; relance a la vente suivante si "Plus tard" — plafond cote JS).
            request_pwa_install_invite(request, "seller")
            return redirect("flash_sales:detail", pk=sale.pk)
        except Exception as e:
            messages.error(request, _error_text(e))

    return render(request, "flash_sales/create.html", {"form": form})


def _assisted_create_view(request, seller):
    """Creation sans rien rediger (interrupteur HAYAFLASH_ASSISTED_SALE).

    Le quota a deja ete verifie par l'appelant. « Refaire » : la vente source est
    toujours recalculee ici, jamais lue d'un identifiant poste.
    """
    previous = last_sale_with_products(seller)
    source = previous if request.GET.get("refaire") else None
    form = AssistedSaleForm(
        request.POST or None, request.FILES or None, seller=seller, source_sale=source
    )
    if request.method == "POST" and form.is_valid():
        try:
            sale = _save_assisted_sale(request, seller, form.cleaned_data, source)
        except Exception as e:
            messages.error(request, _error_text(e))
        else:
            request_pwa_install_invite(request, "seller")
            if source is None:
                messages.success(request, "Vente publiée. Ajoute tes produits.")
                return redirect("products:create", sale_pk=sale.pk)
            messages.success(request, "Vente publiée avec les mêmes produits.")
            return redirect("flash_sales:detail", pk=sale.pk)
    return render(
        request,
        "flash_sales/create_assisted.html",
        _assisted_context(
            form,
            source=source,
            previous=previous,
            shop_category=seller.category,
        ),
    )


def _save_assisted_sale(request, seller, data, source):
    description = data.get("description", "")
    fields = {
        "title": data["title"],
        "description": description,
        "delivery_zone": data.get("delivery_zone", ""),
        "category": data.get("category", ""),
        "cover_image": data.get("cover_image"),
        "max_orders": data.get("max_orders"),
        "teasers": data.get("teasers", ""),
        "description_auto": not description.strip(),
    }
    def save():
        if source is None:
            return create_flash_sale(
                owner=seller, start_time=data["start_time"], end_time=data["end_time"], **fields
            )
        return clone_flash_sale(
            sale=source,
            seller=seller,
            start_time=data["start_time"],
            end_time=data["end_time"],
            overrides=fields,
        )

    if data.get("title_typed"):
        # Note avant les controles d'accroche, qui partent apres la transaction.
        with transaction.atomic():
            sale = save()
            record_typed_title(sale)
    else:
        sale = save()
    audio = request.FILES.get("description_audio")
    if audio:
        save_sale_audio(sale=sale, audio_file=audio)
    return sale


# Champs ranges dans « Plus d'options » : une erreur dans l'un d'eux ouvre le bloc.
_OPTION_FIELDS = {
    "description",
    "duration_preset",
    "custom_duration_minutes",
    "category",
    "delivery_zone",
    "teasers",
    "cover_image",
    "max_orders",
}


_SLOT_ICONS = {"matin": "sunrise", "journee": "sun", "soir": "moon"}


def _assisted_context(form, *, source, previous, shop_category: str) -> dict:
    from products.services.crud import products_for_sale

    # « Refaire » montre les photos ; les epuises sont signales sans bloquer.
    redo_products = products_for_sale(previous) if previous is not None else []
    sold_out = sum(1 for p in redo_products if p.stock_available <= 0) if source else 0
    selected = form["when"].value() or ""
    title = form["title"].value() or ""
    slots = [value for value, _, _ in form.slots] + ["autre"]
    by_category = {
        category: {value: form.proposals_for(value, category=category) for value in slots}
        for category in SaleCategory.values
    }
    # Titre propose perime (creneau passe, autre type) : remis a jour a l'affichage.
    when = selected if selected in slots else "autre"
    title = form.current_title(title, when)
    current = form.proposals_for(when)
    duration = form["duration_preset"].value() or "60"
    typed = bool(title) and proposal_index(title) is None
    headline_data = {}
    if form.headlines:
        listed = any(h.text == title for h in form.headline_list)
        typed = bool(form.data.get("title_typed")) or (typed and not listed)
        headline_data = {"headlines": True, "picked": bool(form.data.get("title_picked"))}
    return {
        "form": form,
        "source": source,
        "has_last_sale": previous is not None,
        "redo_products": redo_products,
        "sold_out_count": sold_out,
        "slots": [
            (value, label, _SLOT_ICONS[moment_for(start)]) for value, label, start in form.slots
        ],
        "selected_when": selected,
        "ideas": [idea for idea in current if idea != title][:2],
        "options_open": bool(_OPTION_FIELDS & set(form.errors)),
        "title_maxlength": max(TITLE_MAX_LENGTH, len(title)),
        "headlines": form.headlines,
        "assist_data": {
            "when": selected,
            "title": title,
            "typed": typed,
            **headline_data,
            "durationPreset": str(duration),
            "category": form["category"].value() or "",
            "shopCategory": shop_category,
            "byCategory": by_category,
        },
    }


@seller_required
def flash_sale_detail_view(request, pk: int):
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    from flash_sales.services.refresh import seller_sale_refresh
    from products.services.crud import products_for_sale

    products = products_for_sale(sale, only_active=False)
    open_blocked_reason = ""
    if sale.status == FlashSaleStatus.SCHEDULED:
        # Explique au vendeur pourquoi sa vente ne s'ouvre pas (regles revérifiees
        # a l'ouverture, cf. FlashSale.open_sale), sans SMS.
        from flash_sales.services.rules import SaleRuleError, enforce_opening_rules

        try:
            enforce_opening_rules(sale)
        except SaleRuleError as exc:
            open_blocked_reason = " ".join(exc.messages)
    headline = {"product_line": product_line(sale.pk)}
    if headlines_enabled() and sale.seller_state in ("upcoming", "live"):
        headline |= {
            "headline_arrows": seller.is_active,
            "headline_notice": replacement_notice(sale),
        }
    return render(
        request,
        "flash_sales/detail.html",
        {
            **headline,
            "sale": sale,
            "products": products,
            "open_blocked_reason": open_blocked_reason,
            "empty_sale": is_empty_sale(sale),
            "assisted": assisted_sale_enabled(),
            "refresh": seller_sale_refresh(sale),
        },
    )


@seller_required
def flash_sale_headline_view(request, pk: int):
    """POST : accroche suivante ou precedente (lot F). Boutique suspendue : refus
    par SuspendedShopReadOnlyMiddleware."""
    if not headlines_enabled():
        raise Http404
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    sale = get_object_or_404(FlashSale, pk=pk, owner=_get_seller(request))
    turn_headline(sale.pk, -1 if request.POST.get("direction") == "prev" else 1)
    return redirect("flash_sales:detail", pk=sale.pk)


@seller_required
def flash_sale_edit_view(request, pk: int):
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    # Lus avant la validation du formulaire, qui ecrit dans l'instance.
    saved_description, saved_auto = sale.description, sale.description_auto
    saved_title = sale.title
    shown_description = request.POST.get("description_initial")
    form = FlashSaleForm(
        request.POST or None,
        request.FILES or None,
        instance=sale,
        seller=seller,
        existing_sale_pk=sale.pk,
    )

    if request.method == "POST" and form.is_valid():
        try:
            data = form.cleaned_data
            description, description_auto = resolve_edited_description(
                posted=data.get("description", ""),
                shown=shown_description,
                saved=saved_description,
                saved_auto=saved_auto,
            )
            typed = headlines_enabled() and data["title"] != saved_title
            # Le titre ecrit est note avant le controle d'accroche de la transaction.
            with transaction.atomic() if typed else nullcontext():
                update_flash_sale(
                    sale=sale,
                    seller=seller,
                    title=data["title"],
                    description=description,
                    description_auto=description_auto,
                    start_time=data["start_time"],
                    end_time=data["end_time"],
                    delivery_zone=data.get("delivery_zone", ""),
                    category=data.get("category", ""),
                    cover_image=data.get("cover_image"),
                    max_orders=data.get("max_orders"),
                    teasers=data.get("teasers", ""),
                )
                if typed:
                    record_typed_title(sale)
            messages.success(request, "Vente mise à jour.")
            return redirect("flash_sales:detail", pk=sale.pk)
        except Exception as e:
            messages.error(request, _error_text(e))

    return render(
        request,
        "flash_sales/create.html",
        {
            "form": form,
            "sale": sale,
            "description_initial": (
                saved_description if shown_description is None else shown_description
            ),
        },
    )


@seller_required
def flash_sale_open_view(request, pk: int):
    if request.method != "POST":
        return redirect("flash_sales:detail", pk=pk)
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    if is_empty_sale(sale):
        messages.error(request, "Ajoute d'abord tes produits.")
        return redirect("flash_sales:detail", pk=pk)
    try:
        sale.open_sale()
        messages.success(request, "Vente ouverte ! Les commandes sont acceptées.")
        try:
            from core.models import audit

            audit(
                "flashsale.opened",
                entity_type="FlashSale",
                entity_id=sale.pk,
                request=request,
                title=sale.title,
            )
        except Exception:
            pass
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("flash_sales:detail", pk=pk)


@seller_required
def flash_sale_close_view(request, pk: int):
    if request.method != "POST":
        return redirect("flash_sales:detail", pk=pk)
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    try:
        sale.close_sale()
        messages.success(request, "Vente fermée.")
        try:
            from core.models import audit

            audit(
                "flashsale.closed",
                entity_type="FlashSale",
                entity_id=sale.pk,
                request=request,
                title=sale.title,
            )
        except Exception:
            pass
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("flash_sales:detail", pk=pk)


@seller_required
def flash_sale_cancel_view(request, pk: int):
    if request.method != "POST":
        return redirect("flash_sales:detail", pk=pk)
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    try:
        sale.cancel_sale()
        messages.success(request, "Vente annulée.")
        try:
            from core.models import audit

            audit(
                "flashsale.cancelled",
                entity_type="FlashSale",
                entity_id=sale.pk,
                request=request,
                title=sale.title,
            )
        except Exception:
            pass
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("flash_sales:list")


# Clone / Reprendre une vente


@seller_required
def flash_sale_clone_view(request, pk: int):
    """Clone une vente et redirige vers l'edition."""
    if request.method != "POST":
        return redirect("flash_sales:detail", pk=pk)
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    try:
        new_sale = clone_flash_sale(sale=sale, seller=seller)
        messages.success(request, "Vente clonée ! Modifiez les dates puis ouvrez-la.")
        request_pwa_install_invite(request, "seller")
        return redirect("flash_sales:edit", pk=new_sale.pk)
    except Exception as e:
        messages.error(request, _error_text(e))
        return redirect("flash_sales:detail", pk=pk)


# Reservations d'interet


@seller_required
def sale_interests_view(request):
    """Liste des reservations d'interet pour toutes les ventes du vendeur."""
    seller = _get_seller(request)
    sales_with_interests = (
        FlashSale.objects.filter(owner=seller, interests__isnull=False)
        .prefetch_related("interests")
        .distinct()
        .order_by("-start_time")
    )
    total_count = SaleInterest.objects.filter(flash_sale__owner=seller).count()
    unshared_ids = set()
    if assisted_sale_enabled():  # vente sans produit : pas de lien vers sa page publique
        listable = FlashSale.objects.filter(listable_sales_q(), owner=seller)
        unshared_ids = {s.pk for s in sales_with_interests} - set(listable.values_list("pk", flat=True))
    ctx = {
        "unshared_ids": unshared_ids,
        "sales_with_interests": sales_with_interests,
        "total_count": total_count,
        **build_notify_context(
            seller, build_sale_url=_public_sale_url_builder(request)
        ),
    }
    return render(request, "flash_sales/interests.html", ctx)


def _public_sale_url_builder(request):
    # Liens des messages WhatsApp « Prévenir mes inscrites » (F12).
    return lambda sale: with_sale_source(
        request.build_absolute_uri(reverse("public_flash_sale", kwargs={"slug": sale.public_slug})),
        "wa",
    )


@seller_required
def sale_interest_contacted_view(request):
    """POST : marque « prevenu » un inscrit (cle = numero normalise) du vendeur connecte.

    Propriete : seules les inscriptions des ventes du vendeur sont lues et modifiees.
    HTMX -> la ligne mise a jour (fragment) ; envoi classique -> redirection.
    """
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    seller = _get_seller(request)
    key = (request.POST.get("key") or "").strip()
    if not key or not mark_contacted(seller, key):
        raise Http404("Inscrit introuvable.")
    if request.headers.get("HX-Request") != "true":
        messages.success(request, "Inscrit marqué comme prévenu.")
        return redirect("flash_sales:interests")
    row = build_notify_row(seller, key, build_sale_url=_public_sale_url_builder(request))
    if row is None:
        raise Http404("Inscrit introuvable.")
    return render(request, "flash_sales/partials/_notify_row.html", {"row": row})


@seller_required
def flash_sale_interests_detail_view(request, pk: int):
    """Reservations d'interet pour une vente specifique."""
    seller = _get_seller(request)
    flash_sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    interests = flash_sale.interests.order_by("-created_at")
    return render(
        request,
        "flash_sales/interests_detail.html",
        {
            "flash_sale": flash_sale,
            "interests": interests,
            "total": interests.count(),
        },
    )


@seller_required
def sale_interests_reset_view(request, pk: int):
    """Supprime toutes les reservations d'une vente (POST uniquement)."""
    if request.method != "POST":
        return redirect("flash_sales:interests")
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=pk, owner=seller)
    deleted_count, _ = SaleInterest.objects.filter(flash_sale=sale).delete()
    messages.success(request, f"{deleted_count} réservation(s) supprimée(s).")
    return redirect("flash_sales:interests")


# Reporting / Analytics (MEDIUM / PRO)


@seller_required
def seller_analytics_view(request):
    """Dashboard analytics — MEDIUM (30j) et PRO (annuel + par vente)."""
    from analytics.services.reporting import (
        get_revenue_timeline,
        get_revenue_timeline_monthly,
        get_top_products,
    )
    from orders.services.dashboard import get_dashboard_kpis

    seller = _get_seller(request)
    sub = get_or_create_subscription(seller)

    if not sub.has_stats:
        return render(request, "flash_sales/analytics_upgrade.html", {"sub": sub})

    # get_dashboard_kpis() prend un User (request.user), pas un SellerProfile.
    kpis = get_dashboard_kpis(request.user)

    timeline_30d = get_revenue_timeline(seller.pk, days=30)

    context = {
        "kpis": kpis,
        "sub": sub,
        "has_advanced_stats": sub.has_advanced_stats,
        # Serialises dans le template via |json_script (CSP : pas de JS inline).
        "timeline": timeline_30d,
        "top_products": get_top_products(seller.pk),
    }

    if sub.has_advanced_stats:
        context["timeline_year"] = get_revenue_timeline_monthly(seller.pk)

    return render(request, "flash_sales/analytics_dashboard.html", context)
