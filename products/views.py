from __future__ import annotations

from django.contrib import messages
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.access import seller_required
from distrib.services.invites import accepted_invites_for
from distrib.services.pricing import product_price_alert
from flash_sales.models import FlashSale

from .forms import ProductForm
from .models import FlashSaleProduct, ProductMedia
from .services import sale_lock
from .services.crud import (
    add_product_image,
    attach_product_to_sale,
    create_product,
    update_product,
)
from .services.deletion import DeletionRefused, delete_catalog_product, deletion_refusal
from .services.images import (
    delete_product_image,
    max_photos_for,
    reorder_images,
    set_image_role,
    set_primary_image,
)
from .services.naming import OTHER_TYPE, screen_catalog


def _get_seller(request):
    return request.user.seller_profile


def _refuse(request, sale, message: str):
    messages.error(request, message)
    return redirect("flash_sales:detail", pk=sale.pk)


def _add_photos(request, product) -> None:
    """Ajoute les photos envoyees. Une photo refusee (format, limite du plan)
    donne un avertissement : le produit, lui, est bien enregistre."""
    refused = []
    for image in request.FILES.getlist("image"):
        try:
            add_product_image(product=product, image_file=image)
        except ValidationError as exc:
            refused.append(f"{image.name} : {' '.join(exc.messages)}")
    for message in refused:
        messages.warning(request, f"Photo non ajoutée. {message}")


@seller_required
def product_create_view(request, sale_pk: int):
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=sale_pk, owner=seller)
    if not sale_lock.can_add_products(sale):  # F-192
        return _refuse(request, sale, sale_lock.MSG_LOCKED)
    simple = getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False)  # lot E
    form = ProductForm(
        request.POST or None,
        request.FILES or None,
        simple_for=seller if simple else None,
    )

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        data.pop("image", None)  # toutes les photos sont lues par _add_photos
        stock = data.pop("stock_initial")
        audio = request.FILES.get("description_audio") or None
        try:
            product = create_product(
                owner=seller, stock=stock, description_audio=audio, **data
            )
            attach_product_to_sale(
                flash_sale=sale,
                product=product,
                display_order=product.display_order,
            )
            _add_photos(request, product)
            messages.success(request, "Produit ajouté.")
            return redirect("flash_sales:detail", pk=sale.pk)
        except Exception as e:
            messages.error(request, str(e))

    context = {"form": form, "sale": sale, "simple": simple}
    if simple:
        context.update(_simple_context(form, seller, sale))
    return render(request, "products/product_form.html", context)


def _simple_context(form, seller, sale) -> dict:
    catalog = screen_catalog(seller, sale.effective_category)
    chosen = form.choices_data()
    if not form.is_bound:
        chosen["family"] = catalog["selected"]
    return {
        "catalog": catalog,
        "chosen": chosen,
        "more_open": form.is_bound and _more_open(form, chosen),
    }


def _more_open(form, chosen: dict) -> bool:
    """Apres une erreur, « Plus d'options » s'ouvre si un champ replie est
    rempli ou en erreur, ou si « Autre » attend un nom."""
    # Champ replie -> valeurs qui comptent comme « non rempli ».
    folded = {
        "name": ("",),
        "description": ("",),
        "unit": ("", "piece"),
        "display_order": ("", "0"),
    }
    if any(name in form.errors for name in folded):
        return True
    if any(form.data.get(name, "").strip() not in empty for name, empty in folded.items()):
        return True
    return bool(chosen["state"] or chosen["brand"]) or (
        chosen["type"] == OTHER_TYPE and not form.data.get("name", "").strip()
    )


@seller_required
def product_edit_view(request, sale_pk: int, pk: int):
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=sale_pk, owner=seller)
    # L'appartenance du produit a CETTE vente passe desormais par le lien
    # FlashSaleProduct (le catalogue est partageable entre ventes) ; on
    # verifie aussi que le produit appartient bien au vendeur (defense en
    # profondeur, au cas ou un lien orphelin existerait).
    fsp = get_object_or_404(
        FlashSaleProduct.objects.select_related("product"),
        flash_sale=sale,
        product_id=pk,
        product__owner=seller,
    )
    if sale_lock.edit_mode(sale) == sale_lock.LOCKED:  # F-192
        return _refuse(request, sale, sale_lock.MSG_LOCKED)
    product = fsp.product
    old_price = product.price  # lu avant la validation, qui modifie l'instance
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    price_alert = None

    valid = request.method == "POST" and form.is_valid()
    if valid and form.cleaned_data["price"] != old_price and sale_lock.in_live_sale(product):
        form.add_error("price", sale_lock.MSG_PRICE)  # F-192
        valid = False
    if valid and form.cleaned_data["price"] != old_price:  # F-195
        alert = product_price_alert(product, form.cleaned_data["price"])
        if alert and request.POST.get("price_confirm") != alert["level"]:
            price_alert, valid = alert, False

    if valid:
        data = form.cleaned_data
        data.pop("image", None)
        data.pop("stock_initial", None)
        audio = request.FILES.get("description_audio") or None
        try:
            if audio:
                data["description_audio"] = audio
            update_product(product=product, **data)
            _add_photos(request, product)
            messages.success(request, "Produit mis à jour.")
            return redirect("flash_sales:detail", pk=sale.pk)
        except Exception as e:
            messages.error(request, str(e))

    return render(
        request,
        "products/product_form.html",
        {
            "form": form,
            "sale": sale,
            "product": product,
            # Prix promo de CETTE vente : le formulaire, lui, modifie le prix normal.
            "sale_price": fsp.promo_price,
            "can_change_sale_price": sale_lock.edit_mode(sale) != sale_lock.LIVE,
            "price_alert": price_alert,
            # Pas de corbeille quand le refus est certain.
            "can_delete": getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False)
            and deletion_refusal(product, simple=True) is None,
            "photos": product.media.filter(media_type=ProductMedia.MediaType.IMAGE),
            "roles": ProductMedia.Role.choices,
            "max_photos": max_photos_for(product),
        },
    )


@seller_required
@require_POST
def product_delete_view(request, sale_pk: int, pk: int):
    """Corbeille de la fiche produit : memes regles que la Publication rapide."""
    if not getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False):
        raise Http404
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=sale_pk, owner=seller)
    link = get_object_or_404(
        FlashSaleProduct.objects.select_related("product"),
        flash_sale=sale,
        product_id=pk,
        product__owner=seller,
    )
    if sale_lock.edit_mode(sale) == sale_lock.LOCKED:  # F-192
        return _refuse(request, sale, sale_lock.MSG_LOCKED)
    name = link.product.name
    try:
        delete_catalog_product(product=link.product, seller=seller, request=request, simple=True)
    except DeletionRefused as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"« {name} » supprimé.")
    return redirect("flash_sales:detail", pk=sale.pk)


@seller_required
@require_POST
def product_photo_view(request, sale_pk: int, pk: int, media_pk: int):
    """Une action sur une photo : principale, monter, descendre, vue, supprimer."""
    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=sale_pk, owner=seller)
    link = get_object_or_404(
        FlashSaleProduct.objects.select_related("product"),
        flash_sale=sale,
        product_id=pk,
        product__owner=seller,
    )
    photos = link.product.media.filter(media_type=ProductMedia.MediaType.IMAGE)
    media = get_object_or_404(photos, pk=media_pk)
    action = request.POST.get("action")
    try:
        if action == "primary":
            set_primary_image(media)
            messages.success(request, "Photo principale mise à jour.")
        elif action == "delete":
            delete_product_image(media)
            messages.success(request, "Photo supprimée.")
        elif action == "role":
            set_image_role(media, request.POST.get("role", ""))
            media.refresh_from_db()
            messages.success(request, f"Vue enregistrée : {media.get_role_display()}.")
        elif action in ("up", "down"):
            ids = list(photos.values_list("pk", flat=True))
            i = ids.index(media.pk)
            j = i - 1 if action == "up" else i + 1
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                reorder_images(link.product, ids)
                messages.success(request, "Photo déplacée.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    # #photos : la page reste sur la section des photos au lieu de remonter en haut.
    return redirect(reverse("products:edit", args=[sale.pk, link.product_id]) + "#photos")


@seller_required
def quick_publish_view(request, flash_sale_pk: int):
    """Page "Publication rapide" : grille editable pour gerer 20+ produits
    en une fois (catalogue reutilisable + upload d'images groupe). Les
    mutations elles-memes passent par l'API DRF (products/api.py), cette
    vue ne fait que rendre le shell HTML/Alpine avec les URLs d'API.
    """
    from django.urls import reverse

    seller = _get_seller(request)
    sale = get_object_or_404(FlashSale, pk=flash_sale_pk, owner=seller)
    mode = sale_lock.edit_mode(sale)  # F-192
    if mode == sale_lock.LOCKED:
        return _refuse(request, sale, sale_lock.MSG_LOCKED)

    simple = getattr(settings, "HAYAFLASH_SIMPLE_PRODUCT", False)  # lot E
    return render(
        request,
        "products/quick_publish.html",
        {
            "flash_sale": sale,
            "simple": simple,
            "catalog": screen_catalog(seller, sale.effective_category) if simple else None,
            "is_live_sale": mode == sale_lock.LIVE,
            # F-193 : acces direct au catalogue de ses grossistes.
            "wholesaler_invites": accepted_invites_for(seller)
            if settings.DISTRIB_ENABLED
            else [],
            "api_catalog_url": reverse(
                "flashsaleproduct-catalog", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_bulk_update_url": reverse(
                "flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_preview_images_url": reverse(
                "flashsaleproduct-preview-images", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_add_image_url": reverse(
                "flashsaleproduct-add-image", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_assign_image_url": reverse(
                "flashsaleproduct-assign-image", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_duplicate_url": reverse(
                "flashsaleproduct-duplicate-from", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_archive_product_url": reverse(
                "flashsaleproduct-archive-product", kwargs={"flash_sale_pk": sale.pk}
            ),
            "api_delete_product_url": reverse(
                "flashsaleproduct-delete-product", kwargs={"flash_sale_pk": sale.pk}
            ),
            "previous_sales": FlashSale.objects.filter(owner=seller)
            .exclude(pk=sale.pk)
            .order_by("-start_time")[:10],
        },
    )


@staff_member_required
def admin_quick_publish_view(request, seller_id: int, flash_sale_pk: int):
    """Meme page que quick_publish_view, mais pour le support client : un
    staff Django agit pour le compte d'un vendeur (selectionne par
    seller_id), utile en phase de test / accompagnement. Les appels API
    portent ?seller_id=<id> pour que SellerOwnershipMixin resolve le bon
    vendeur (voir products/mixins.py)."""
    from django.urls import reverse

    from accounts.models import SellerProfile

    seller = get_object_or_404(SellerProfile, pk=seller_id)
    sale = get_object_or_404(FlashSale, pk=flash_sale_pk, owner=seller)

    qs = f"?seller_id={seller.pk}"

    return render(
        request,
        "products/quick_publish.html",
        {
            "flash_sale": sale,
            "is_admin": True,
            "impersonated_seller": seller,
            "api_catalog_url": reverse(
                "flashsaleproduct-catalog", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_bulk_update_url": reverse(
                "flashsaleproduct-bulk-update", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_preview_images_url": reverse(
                "flashsaleproduct-preview-images", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_add_image_url": reverse(
                "flashsaleproduct-add-image", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_assign_image_url": reverse(
                "flashsaleproduct-assign-image", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_duplicate_url": reverse(
                "flashsaleproduct-duplicate-from", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_archive_product_url": reverse(
                "flashsaleproduct-archive-product", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "api_delete_product_url": reverse(
                "flashsaleproduct-delete-product", kwargs={"flash_sale_pk": sale.pk}
            )
            + qs,
            "previous_sales": FlashSale.objects.filter(owner=seller)
            .exclude(pk=sale.pk)
            .order_by("-start_time")[:10],
        },
    )
