"""Vues HayaStudio V1 (SPEC_09). FBV ; toute requete est filtree par boutique."""

from __future__ import annotations

from functools import wraps
from pathlib import PurePosixPath
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.html import strip_tags
from django.views.decorators.http import require_POST, require_safe

from accounts.models import SellerProfile
from core.validators import validate_file_field

from .forms import BrandKitForm, ProcessForm
from .models import ShopBrandKit, StudioAsset, StudioCreation, StudioJob, StudioSettings
from .services import access, limits, processing

CONTENT_TYPES = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def studio_view(view):
    """Studio actif + compte connecte (vendeuse ou staff) + boutique resolue."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not settings.STUDIO_ENABLED:
            raise Http404
        shop = access.resolve_shop(request)
        if shop is None:
            return _shop_picker(request)
        request.studio_shop = shop
        return view(request, *args, **kwargs)

    return login_required(wrapped)


def _shop_picker(request):
    shops = SellerProfile.objects.select_related("user").order_by("business_name", "id")[:300]
    return render(request, "studio/pick_shop.html", {"shops": shops, "label": access.shop_label})


def _ctx(request, **extra):
    shop = request.studio_shop
    return {
        "shop": shop,
        "shop_name": access.shop_label(shop),
        "is_staff_mode": request.user.is_staff,
        "is_seller_user": getattr(request.user, "seller_profile", None) is not None,
        "shop_qs": f"?shop={shop.pk}" if request.user.is_staff else "",
        "remaining": limits.remaining_today(shop, is_staff=request.user.is_staff),
        **extra,
    }


@login_required
def pick(request):
    """Staff : oublier la boutique courante et en choisir une autre."""
    if not settings.STUDIO_ENABLED or not request.user.is_staff:
        raise Http404
    request.session.pop(access.SESSION_KEY, None)
    return _shop_picker(request)


@studio_view
def home(request):
    shop = request.studio_shop
    assets = StudioAsset.objects.filter(shop=shop).prefetch_related("creations")[:60]
    return render(request, "studio/home.html", _ctx(request, assets=assets))


@studio_view
@require_POST
def upload(request):
    shop = request.studio_shop
    files = request.FILES.getlist("photos")
    cfg = StudioSettings.get()
    if not files:
        messages.error(request, "Choisis au moins une photo.")
        return redirect(_url("studio:home", request))
    if len(files) > cfg.max_batch:
        messages.error(request, f"Maximum {cfg.max_batch} photos à la fois.")
        return redirect(_url("studio:home", request))
    created, rejected = [], 0
    for f in files:
        asset = StudioAsset(shop=shop, original=f, original_name=_clean_name(f.name), uploaded_by=request.user)
        try:
            validate_file_field(asset, "original")
            from PIL import Image

            f.seek(0)
            with Image.open(f) as im:
                asset.width, asset.height = im.size
            f.seek(0)
        except ValidationError:
            rejected += 1
            continue
        asset.save()
        created.append(asset)
    if created:
        messages.success(request, f"{len(created)} photo{'s' if len(created) > 1 else ''} ajoutée{'s' if len(created) > 1 else ''}.")
    if rejected:
        messages.error(request, f"{rejected} fichier{'s' if rejected > 1 else ''} refusé{'s' if rejected > 1 else ''} (JPEG, PNG ou WebP, 10 Mo max).")
    if len(created) == 1:
        return redirect(_url("studio:photo", request, created[0].pk))
    return redirect(_url("studio:home", request))


@studio_view
def photo(request, pk: int):
    shop = request.studio_shop
    asset = get_object_or_404(StudioAsset, pk=pk, shop=shop)
    form = ProcessForm(initial=processing.default_params(shop))
    return render(request, "studio/photo.html", _ctx(
        request, asset=asset, form=form, creations=asset.creations.all(),
        job=asset.jobs.filter(status__in=["pending", "processing"]).first(),
    ))


@studio_view
@require_POST
def process(request, pk: int):
    shop = request.studio_shop
    asset = get_object_or_404(StudioAsset, pk=pk, shop=shop)
    form = ProcessForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Réglages invalides.")
        return redirect(_url("studio:photo", request, pk))
    if asset.jobs.filter(status__in=["pending", "processing"]).exists():
        messages.info(request, "Cette photo est déjà en cours de traitement.")
        return redirect(_url("studio:photo", request, pk))
    try:
        limits.check_quota(shop, is_staff=request.user.is_staff)
    except limits.QuotaExceeded as exc:
        messages.error(request, str(exc))
        return redirect(_url("studio:photo", request, pk))
    job = StudioJob.objects.create(asset=asset, shop=shop, params=form.cleaned_data)
    from .tasks import process_job

    process_job.delay(job.pk)
    return redirect(_url("studio:photo", request, pk))


@studio_view
def job_status(request, pk: int):
    """Fragment HTMX : interroge toutes les 2 s tant que le traitement n'est pas fini."""
    job = get_object_or_404(StudioJob, pk=pk, shop=request.studio_shop)
    resp = render(request, "studio/_job_status.html", _ctx(
        request, job=job, creations=job.asset.creations.all(), asset=job.asset))
    resp["Cache-Control"] = "no-store"
    return resp


@studio_view
@require_POST
def delete_asset(request, pk: int):
    asset = get_object_or_404(StudioAsset, pk=pk, shop=request.studio_shop)
    asset.delete()
    messages.success(request, "Photo supprimée.")
    return redirect(_url("studio:home", request))


@studio_view
@require_POST
def delete_creation(request, pk: int):
    c = get_object_or_404(StudioCreation, pk=pk, shop=request.studio_shop)
    asset_id = c.asset_id
    c.delete()
    return redirect(_url("studio:photo", request, asset_id))


@studio_view
def brand(request):
    shop = request.studio_shop
    kit, _ = ShopBrandKit.objects.get_or_create(shop=shop)
    form = BrandKitForm(request.POST or None, request.FILES or None, instance=kit)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Charte enregistrée.")
        return redirect(_url("studio:brand", request))
    return render(request, "studio/brand.html", _ctx(request, form=form, kit=kit))


@require_safe
@studio_view
def file(request, kind: str, pk: int):
    """Sert un fichier apres controle d'acces par boutique (404 pour tout autre cas)."""
    shop = request.studio_shop
    if kind == "original":
        field = get_object_or_404(StudioAsset, pk=pk, shop=shop).original
    elif kind == "creation":
        field = get_object_or_404(StudioCreation, pk=pk, shop=shop).image
    elif kind == "logo":
        field = get_object_or_404(ShopBrandKit, pk=pk, shop=shop).logo
    else:
        raise Http404
    name = field.name if field else ""
    if not name or ".." in name or not field.storage.exists(name):
        raise Http404
    ctype = CONTENT_TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")
    if settings.PROTECTED_MEDIA_X_ACCEL_REDIRECT:
        resp = HttpResponse(content_type=ctype)
        resp["X-Accel-Redirect"] = settings.PROTECTED_MEDIA_URL_PREFIX + quote(name)
    else:
        resp = FileResponse(field.open("rb"), content_type=ctype)
    resp["Cache-Control"] = "private, max-age=300"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def _clean_name(name: str) -> str:
    return strip_tags(PurePosixPath((name or "photo").replace("\\", "/")).name)[:120]


def _url(name: str, request, *args) -> str:
    from django.urls import reverse

    url = reverse(name, args=args)
    return url + (f"?shop={request.studio_shop.pk}" if request.user.is_staff else "")
