"""Vues HayaStudio V1 (SPEC_09). FBV ; toute requete est filtree par boutique."""

from __future__ import annotations

from functools import wraps
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
import uuid
from datetime import timedelta

from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import strip_tags
from django.views.decorators.http import require_POST, require_safe

from accounts.models import SellerProfile
from core.validators import MAX_IMAGE_BYTES, validate_file_field

from django.contrib.admin.views.decorators import staff_member_required
from django.utils import timezone
from django.utils.formats import date_format

from .forms import BrandKitForm, PosterForm, ProcessForm
from .models import ShopBrandKit, StudioAsset, StudioCreation, StudioJob, StudioSettings
from .services import access, apply, dispatch, images, limits, lots, naming, posters, processing, stats

CONTENT_TYPES = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
MAX_UPLOAD_MB = MAX_IMAGE_BYTES // (1024 * 1024)  # la limite affichee est celle du validateur
UPLOAD_KEY_TTL = 3600  # un reessai dans l'heure ne cree pas de doublon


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
    cfg = StudioSettings.get()
    return render(request, "studio/home.html", _ctx(
        request, assets=assets, lots=lots.recent_lots(shop), max_batch=cfg.max_batch,
        daily_limit=cfg.daily_limit_per_shop, max_upload_mb=MAX_UPLOAD_MB,
        max_upload_bytes=MAX_IMAGE_BYTES, max_side=images.MAX_WORK_SIDE,
    ))


def _save_upload(request, f, batch) -> StudioAsset:
    """Valide puis enregistre une photo importee ; `ValidationError` si le fichier est refuse."""
    from PIL import Image

    asset = StudioAsset(
        shop=request.studio_shop, batch=batch, original=f, original_name=_clean_name(f.name),
        uploaded_by=request.user,
    )
    validate_file_field(asset, "original")
    f.seek(0)
    with Image.open(f) as im:
        asset.width, asset.height = im.size
    f.seek(0)
    asset.save()
    return asset


def _upload_one(request):
    """Envoi photo par photo (static/js/hf-studio-upload.js) : reponse JSON, reessai sans doublon."""
    shop = request.studio_shop

    def refused(message):
        return JsonResponse({"error": message}, status=400)

    raw_batch = request.POST.get("batch", "")
    try:
        batch = uuid.UUID(raw_batch) if raw_batch else None
    except ValueError:
        return refused("Lot invalide. Recharge la page.")
    key, f = request.POST.get("key", "")[:64], request.FILES.get("photos")
    if not key or f is None:
        return refused("Aucune photo reçue.")
    cache_key = f"studio:upload:{shop.pk}:{batch}:{key}"
    asset = StudioAsset.objects.filter(shop=shop, pk=cache.get(cache_key) or 0).first()
    if asset is None:
        max_batch = StudioSettings.get().max_batch
        if batch and StudioAsset.objects.filter(shop=shop, batch=batch).count() >= max_batch:
            return refused(f"Maximum {max_batch} photos à la fois.")
        try:
            asset = _save_upload(request, f, batch)
        except ValidationError as exc:
            return refused(" ".join(exc.messages))
        cache.set(cache_key, asset.pk, UPLOAD_KEY_TTL)
    return JsonResponse({
        "asset": asset.pk,
        "photo_url": _url("studio:photo", request, asset.pk),
        "batch_url": _url("studio:batch", request, str(batch)) if batch else "",
    })


@studio_view
@require_POST
def upload(request):
    if request.headers.get("X-Studio-Upload"):
        return _upload_one(request)
    files = request.FILES.getlist("photos")
    cfg = StudioSettings.get()
    if not files:
        messages.error(request, "Choisis au moins une photo.")
        return redirect(_url("studio:home", request))
    if len(files) > cfg.max_batch:
        messages.error(request, f"Maximum {cfg.max_batch} photos à la fois.")
        return redirect(_url("studio:home", request))
    created, rejected = [], 0
    batch = uuid.uuid4() if len(files) > 1 else None
    for f in files:
        try:
            created.append(_save_upload(request, f, batch))
        except ValidationError:
            rejected += 1
    if created:
        messages.success(request, f"{len(created)} photo{'s' if len(created) > 1 else ''} ajoutée{'s' if len(created) > 1 else ''}.")
    if rejected:
        messages.error(request, f"{rejected} fichier{'s' if rejected > 1 else ''} refusé{'s' if rejected > 1 else ''} (JPEG, PNG ou WebP, {MAX_UPLOAD_MB} Mo max).")
    if len(created) == 1:
        return redirect(_url("studio:photo", request, created[0].pk))
    if len(created) > 1:
        return redirect(_url("studio:batch", request, str(batch)))
    return redirect(_url("studio:home", request))


@studio_view
def photo(request, pk: int):
    shop = request.studio_shop
    asset = get_object_or_404(StudioAsset, pk=pk, shop=shop)
    dispatch.expire_stale(shop)
    form = ProcessForm(initial=processing.default_params(shop))
    last = asset.jobs.first()  # le plus recent : en cours (on suit) ou en echec (on l'explique)
    return render(request, "studio/photo.html", _ctx(
        request, asset=asset, form=form, creations=asset.creations.all(),
        job=last if last and last.status != StudioJob.Status.DONE else None,
        slow=_is_slow(asset.jobs.all()),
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
    dispatch.expire_stale(shop)
    if asset.jobs.filter(status__in=["pending", "processing"]).exists():
        messages.info(request, "Cette photo est déjà en cours de traitement.")
        return redirect(_url("studio:photo", request, pk))
    try:
        limits.check_quota(shop, is_staff=request.user.is_staff)
    except limits.QuotaExceeded as exc:
        messages.error(request, str(exc))
        return redirect(_url("studio:photo", request, pk))
    job = StudioJob.objects.create(asset=asset, shop=shop, params=form.cleaned_data)
    if not dispatch.send(job):
        messages.error(request, dispatch.SEND_FAILED_MESSAGE)
    return redirect(_url("studio:photo", request, pk))


@studio_view
def job_status(request, pk: int):
    """Fragment HTMX : interroge toutes les 2 s tant que le traitement n'est pas fini."""
    dispatch.expire_stale(request.studio_shop)
    job = get_object_or_404(StudioJob, pk=pk, shop=request.studio_shop)
    resp = render(request, "studio/_job_status.html", _ctx(
        request, job=job, creations=job.asset.creations.all(), asset=job.asset, slow=_is_slow([job])))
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
        creation = get_object_or_404(StudioCreation, pk=pk, shop=shop)
        field = creation.image
    elif kind == "logo":
        field = get_object_or_404(ShopBrandKit, pk=pk, shop=shop).logo
    else:
        raise Http404
    name = field.name if field else ""
    if not name or ".." in name or not field.storage.exists(name):
        raise Http404
    ctype = CONTENT_TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")
    if kind == "creation" and request.GET.get("dl") in ("jpg", "webp"):
        return _download(field, request.GET["dl"], naming.download_stem(creation))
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


def _download(field, fmt: str, stem: str):
    """Export a la demande : JPG (reseaux sociaux) ou WebP (site)."""
    from PIL import Image

    with field.open("rb") as fh, Image.open(fh) as im:
        data = images_encode(im.convert("RGB"), fmt)
    resp = HttpResponse(data, content_type="image/jpeg" if fmt == "jpg" else "image/webp")
    resp["Content-Disposition"] = f'attachment; filename="{stem}.{fmt}"'
    resp["Cache-Control"] = "private, no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def images_encode(img, fmt):
    from .services import images

    return images.encode(img, fmt, quality=90 if fmt == "jpg" else 85)


def _safe_back(request, default: str) -> str:
    back = request.POST.get("back", "")
    if back.startswith("/studio/") and not back.startswith("//"):
        return back
    return default


SLOW_AFTER_SECONDS = 30


def _is_slow(jobs) -> bool:
    """Un traitement en attente depuis plus de 30 s : on rassure (calcul serveur, sans script)."""
    limit = timezone.now() - timedelta(seconds=SLOW_AFTER_SECONDS)
    return any(j.created_at < limit for j in jobs if j.status in ("pending", "processing"))


def _progress(assets) -> dict:
    """Photos du lot traitees : une creation, ou un dernier traitement termine en echec."""
    done = sum(
        1 for a in assets
        if a.creations.all() or (a.jobs.all() and a.jobs.all()[0].status == "failed")
    )
    started = any(a.jobs.all() or a.creations.all() for a in assets)
    return {"done": done, "total": len(assets), "show": started}


def _pending_jobs(qs):
    return qs.filter(status__in=["pending", "processing"])


@studio_view
def creation_detail(request, pk: int):
    c = get_object_or_404(StudioCreation.objects.select_related("asset", "product"), pk=pk, shop=request.studio_shop)
    source = None
    if c.kind == StudioCreation.Kind.POSTER:
        source = StudioCreation.objects.filter(
            shop=request.studio_shop, asset_id=c.asset_id, kind=StudioCreation.Kind.PHOTO,
        ).exclude(review=StudioCreation.Review.IGNORED).values_list("pk", flat=True).first()
    return render(request, "studio/creation.html", _ctx(
        request, share=_share_info(request, c), c=c, products=apply.shop_products(request.studio_shop) if not c.applied_media_id else [],
        source_photo=source,
    ))


def _share_info(request, c) -> dict | None:
    """Texte et lien envoyes avec une affiche « Vente flash » (le lien d'une image ne se touche pas)."""
    sale = c.sale
    if not sale or sale.owner_id != c.shop_id:
        return None
    from flash_sales.services.sale_products import is_empty_sale

    if is_empty_sale(sale):
        return None
    from analytics.services.sale_source import with_sale_source
    from analytics.services.share_links import flash_sale_public_path, get_public_base_url

    url = with_sale_source(get_public_base_url(request) + flash_sale_public_path(sale.public_slug), "wa")
    shop_name = sale.owner.business_name or sale.owner.user.display_name
    text = f"{sale.title} chez {shop_name} : {url}"
    ended = bool(sale.closed_at) or sale.end_time <= timezone.now()
    return {"url": url, "text": text, "wa_url": f"https://wa.me/?text={quote(text)}", "ended": ended}


@studio_view
@require_POST
def apply_creation(request, pk: int):
    shop = request.studio_shop
    c = get_object_or_404(StudioCreation, pk=pk, shop=shop)
    product = get_object_or_404(apply.shop_products(shop), pk=request.POST.get("product") or 0)
    try:
        apply.apply_to_product(c, product, primary=bool(request.POST.get("primary")))
        messages.success(request, f"Image ajoutée aux photos de « {product.name} ».")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect(_safe_back(request, _url("studio:creation", request, pk)))


@studio_view
@require_POST
def review_creation(request, pk: int):
    """Mode lot : Garder / Ignorer (et rattacher a un produit en gardant)."""
    shop = request.studio_shop
    c = get_object_or_404(StudioCreation, pk=pk, shop=shop)
    default = _url("studio:creation", request, pk)
    if request.POST.get("decision") == "restore":
        if c.review == StudioCreation.Review.IGNORED:
            c.review, c.reviewed_at = StudioCreation.Review.PENDING, None
            c.save(update_fields=["review", "reviewed_at"])
            messages.info(request, "Photo remise dans « À trier ».")
        return redirect(_safe_back(request, default))
    if request.POST.get("decision") == "ignore":
        if c.applied_media_id:
            messages.error(request, "Cette image est déjà dans un produit : elle est gardée.")
        else:
            c.review, c.reviewed_at = StudioCreation.Review.IGNORED, timezone.now()
            c.save(update_fields=["review", "reviewed_at"])
            messages.info(request, "Photo ignorée.")
        return redirect(_safe_back(request, default))
    c.review, c.reviewed_at = StudioCreation.Review.KEPT, timezone.now()
    c.save(update_fields=["review", "reviewed_at"])
    if not request.POST.get("product"):
        messages.success(request, "Photo gardée dans HayaStudio.")
    if request.POST.get("product"):
        product = get_object_or_404(apply.shop_products(shop), pk=request.POST["product"])
        try:
            apply.apply_to_product(c, product, primary=bool(request.POST.get("primary")))
            messages.success(request, f"Ajoutée à « {product.name} ».")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
    return redirect(_safe_back(request, default))


@studio_view
@require_POST
def unapply_creation(request, pk: int):
    """« Retirer du produit » : la photo quitte le produit et revient dans « À trier »."""
    shop = request.studio_shop
    c = get_object_or_404(StudioCreation.objects.select_related("product"), pk=pk, shop=shop)
    name = c.product.name if c.product_id else ""
    try:
        apply.remove_from_product(c)
        messages.success(request, f"Photo retirée de « {name} ». Elle est de retour dans « À trier ».")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect(_safe_back(request, _url("studio:creation", request, pk)))


TABS = ("trier", "ajoutees", "ignorees")


def _bucket(asset) -> str:
    """Onglet d'une photo du lot : ajoutee a un produit, ignoree, ou encore a trier."""
    c = next(iter(asset.creations.all()), None)
    if c and c.applied_media_id:
        return "ajoutees"
    if c and c.review == StudioCreation.Review.IGNORED:
        return "ignorees"
    return "trier"  # y compris « pas encore traitee » et « echec » : elles demandent encore une action


def _tab_context(request, assets) -> dict:
    tab = request.GET.get("onglet")
    tab = tab if tab in TABS else "trier"
    groups = {key: [] for key in TABS}
    for a in assets:
        groups[_bucket(a)].append(a)

    def query(key):
        params = {"onglet": key}
        if request.user.is_staff:
            params["shop"] = request.studio_shop.pk
        return "?" + urlencode(params)

    return {
        "tab": tab, "shown": groups[tab], "tab_qs": query(tab),
        "counts": {key: len(items) for key, items in groups.items()},
        "tab_links": {key: query(key) for key in TABS},
    }


def _new_product_target(request):
    """Ou creer un produit depuis un lot : la vente la plus recente qui accepte encore des produits."""
    if request.user.is_staff:
        return None
    from flash_sales.models import FlashSale
    from products.services import sale_lock

    for sale in FlashSale.objects.filter(owner=request.studio_shop).order_by("-created_at")[:10]:
        if sale_lock.can_add_products(sale):
            return {"url": reverse("products:create", args=[sale.pk]), "sale": sale}
    return {"url": reverse("flash_sales:create"), "sale": None}


def _batch_assets(request, token):
    try:
        token = uuid.UUID(str(token))
    except ValueError:
        raise Http404 from None
    dispatch.expire_stale(request.studio_shop)
    # Le lot trie des photos : une affiche faite depuis une photo ne doit pas prendre sa carte.
    photos = Prefetch("creations", queryset=StudioCreation.objects.filter(kind=StudioCreation.Kind.PHOTO).select_related("product"))
    assets = list(StudioAsset.objects.filter(shop=request.studio_shop, batch=token).prefetch_related(photos, "jobs"))
    if not assets:
        raise Http404
    return token, assets


@studio_view
def batch(request, token):
    token, assets = _batch_assets(request, token)
    to_process_count = sum(
        1 for a in assets
        if not a.creations.all() and not any(j.status in ("pending", "processing") for j in a.jobs.all())
    )
    return render(request, "studio/batch.html", _ctx(
        request, token=token, assets=assets, to_process_count=to_process_count,
        form=ProcessForm(initial=processing.default_params(request.studio_shop)),
        products=apply.shop_products(request.studio_shop), waiting=_waiting(assets),
        progress=_progress(assets), slow=_is_slow(j for a in assets for j in a.jobs.all()),
        new_product=_new_product_target(request), **_tab_context(request, assets),
        to_process=any(not a.creations.all() for a in assets),
    ))


def _waiting(assets) -> bool:
    return any(j.status in ("pending", "processing") for a in assets for j in a.jobs.all())


@studio_view
def batch_list(request, token):
    """Fragment HTMX du lot (rafraichi tant que des photos sont en traitement)."""
    token, assets = _batch_assets(request, token)
    resp = render(request, "studio/_batch_list.html", _ctx(
        request, token=token, assets=assets, products=apply.shop_products(request.studio_shop), waiting=_waiting(assets),
        progress=_progress(assets), slow=_is_slow(j for a in assets for j in a.jobs.all()),
        new_product=_new_product_target(request), **_tab_context(request, assets)))
    resp["Cache-Control"] = "no-store"
    return resp


@studio_view
@require_POST
def batch_process(request, token):
    """Meme reglage pour tout le lot : un traitement par photo pas encore traitee."""
    shop = request.studio_shop
    token, assets = _batch_assets(request, token)
    form = ProcessForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Réglages invalides.")
        return redirect(_url("studio:batch", request, str(token)))
    todo = [a for a in assets if not a.creations.exists() and not _pending_jobs(a.jobs).exists()]
    if not todo:
        messages.info(request, "Toutes les photos du lot sont déjà traitées.")
        return redirect(_url("studio:batch", request, str(token)))
    try:
        limits.check_quota(shop, is_staff=request.user.is_staff, count=len(todo))
    except limits.QuotaExceeded as exc:
        messages.error(request, str(exc))
        return redirect(_url("studio:batch", request, str(token)))
    for a in todo:
        job = StudioJob.objects.create(asset=a, shop=shop, params=form.cleaned_data)
        if not dispatch.send(job):
            # Broker indisponible : inutile d'essayer les photos suivantes.
            messages.error(request, dispatch.SEND_FAILED_MESSAGE)
            break
    return redirect(_url("studio:batch", request, str(token)))


def _poster_prefill(shop, creation_id):
    c = StudioCreation.objects.filter(pk=creation_id, shop=shop).select_related("product", "asset__product").first()
    product = c and (c.product or c.asset.product)
    if product:
        return {"creation": c.pk, "name": product.name, "price": int(product.price)}
    return {"creation": c.pk} if c else {}


@studio_view
def poster_new(request):
    shop = request.studio_shop
    creations = StudioCreation.objects.filter(shop=shop, kind=StudioCreation.Kind.PHOTO).exclude(
        review=StudioCreation.Review.IGNORED)[:60]
    sales = _open_sales(shop)
    if request.method == "POST":
        form = PosterForm(request.POST, shop=shop)
        if form.is_valid():
            c = _make_poster(request, shop, form.cleaned_data)
            return redirect(_url("studio:creation", request, c.pk))
        # Page re-affichee avec des erreurs : on garde le modele et les photos deja choisis.
        selected = {int(v) for v in request.POST.getlist("creations") if v.isdigit()}
        current = request.POST.get("template")
    else:
        form = PosterForm(initial=_poster_prefill(shop, request.GET.get("creation")), shop=shop)
        selected = {form.initial["creation"]} if form.initial.get("creation") else set()
        current = None
    valid = {value for value, _label in form.fields["template"].choices}
    return render(request, "studio/poster.html", _ctx(
        request, form=form, creations=creations, sales=sales, selected=selected,
        current_template=current if current in valid else StudioCreation.Poster.PRICE))


def _open_sales(shop):
    from flash_sales.models import FlashSale

    return FlashSale.objects.filter(owner=shop).order_by("-start_time")[:20]


def _load(creation):
    from PIL import Image

    with creation.image.open("rb") as fh:
        im = Image.open(fh)
        im.load()
    return im


def _make_poster(request, shop, d):
    from django.core.files.base import ContentFile
    kit = ShopBrandKit.objects.filter(shop=shop).first()
    brand = posters.Brand(
        color=posters.images.parse_hex(kit.primary_color) if kit else posters.BRAND_RGB,
        font=kit.font if kit else "poppins",
        shop_name=access.shop_label(shop),
        logo=_logo(kit),
    )
    chosen = list(d["creations"])
    data = posters.PosterData(name=d["name"], price=d["price"], old_price=d["old_price"], subtitle=d["subtitle"])
    if d["template"] == "grid":
        data.items = [(c.product.name if c.product_id else "", int(c.product.price) if c.product_id else None) for c in chosen]
        data.items = [(d["name"] if i == 0 and d["name"] else n, d["price"] if i == 0 and d["price"] is not None else p)
                      for i, (n, p) in enumerate(data.items)]
    if d["template"] == "flash":
        sale = d["sale"]
        if sale:
            from analytics.services.sale_source import with_sale_source
            from analytics.services.share_links import flash_sale_public_path, get_public_base_url

            public_url = get_public_base_url(request) + flash_sale_public_path(sale.public_slug)
            data.qr = posters.make_qr(with_sale_source(public_url, "qr"))
            data.link = public_url.split("://", 1)[-1].split("/", 1)[0]
            _use_sale_price(data, sale, chosen[0])
            data.name = data.name or sale.title
            data.subtitle = _sale_moment(sale)
    img = posters.render(d["template"], brand, data, [_load(c) for c in chosen])
    out = StudioCreation(
        shop=shop, asset=chosen[0].asset, kind=StudioCreation.Kind.POSTER, poster=d["template"],
        fmt="9:16" if d["template"] == "grid" else "4:5", review=StudioCreation.Review.KEPT,
        product=chosen[0].product, sale=d["sale"] if d["template"] == "flash" else None,
    )
    out.image.save("a.webp", ContentFile(posters.export(img, "webp")), save=False)
    out.save()
    return out


def _use_sale_price(data, sale, creation) -> None:
    """L'affiche annonce le prix facture dans la vente, sauf si la vendeuse en a saisi un autre."""
    product = creation.product or creation.asset.product
    if not product:
        return
    link = sale.flash_sale_products.filter(product=product, is_active=True).first()
    if not link:
        return
    catalog = int(product.price)
    sale_price = int(link.promo_price) if link.promo_price is not None else catalog
    if data.price is None or data.price == catalog:  # champ vide ou pre-rempli avec le prix catalogue
        data.price = sale_price
        if sale_price < catalog and not data.old_price:
            data.old_price = catalog
    data.name = data.name or product.name


def _sale_moment(sale) -> str:
    """Date et heures reelles de la vente : « Jeudi 17 décembre, de 08h00 à 10h00 »."""
    start, end = timezone.localtime(sale.start_time), timezone.localtime(sale.end_time)
    day = date_format(start, "l j F")
    return f"{day[:1].upper()}{day[1:]}, de {start:%Hh%M} à {end:%Hh%M}"


def _logo(kit):
    if kit and kit.logo:
        try:
            from PIL import Image

            with kit.logo.open("rb") as fh:
                im = Image.open(fh)
                im.load()
            return im
        except Exception:
            return None
    return None


@staff_member_required
def indicators(request):
    if not settings.STUDIO_ENABLED:
        raise Http404
    return render(request, "studio/indicators.html", {"s": stats.indicators(30)})
