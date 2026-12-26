"""Services CRUD pour les ventes flash (vendeur authentifie)."""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from core.validators import validate_file_field
from flash_sales.models import FlashSale, FlashSaleStatus
from flash_sales.services.description import refresh_auto_description_safely
from flash_sales.services.market_windows import (
    fits_market,
    market_windows_enabled,
    next_window_starts,
    window_end,
)
from flash_sales.services.rules import (  # noqa: F401  (re-export : API historique)
    SaleRuleError,
    can_seller_create_sale,
    enforce_creation_rules,
)

SHOP_SUSPENDED_MESSAGE = (
    "Cette boutique est suspendue : création de vente impossible pour le moment. "
    "Contactez l'équipe HayaFlash."
)


def _ensure_shop_can_sell(owner) -> None:
    """Une boutique suspendue (SellerProfile.is_active faux) ne lance plus de vente."""
    if not owner.is_active:
        raise SaleRuleError(SHOP_SUSPENDED_MESSAGE)


def _to_minute(value):
    """Les formulaires saisissent des minutes : les secondes ne comptent pas."""
    return value.replace(second=0, microsecond=0)


def _copy_times(now):
    """Dates provisoires d'une copie : J+1, 2 h. Plages du marche activees et
    creneau ferme : prochaine ouverture apres J+1, sans depasser la fermeture."""
    start = now + timedelta(days=1)
    end = start + timedelta(hours=2)
    if market_windows_enabled() and not fits_market(start, end):
        start = next_window_starts(start, 1)[0]
        end = min(start + timedelta(hours=2), window_end(start))
    return start, end


def create_flash_sale(
    *,
    owner,
    title: str,
    description: str = "",
    start_time,
    end_time,
    delivery_zone: str = "",
    category: str = "",
    cover_image=None,
    max_orders: int | None = None,
    teasers: str = "",
    description_auto: bool = False,
) -> FlashSale:
    """Cree une nouvelle vente flash pour un vendeur."""
    _ensure_shop_can_sell(owner)
    if end_time <= start_time:
        raise ValidationError("La date de fin doit être après la date de début.")
    if start_time < timezone.now():
        raise ValidationError("La date de début ne peut pas être dans le passé.")
    enforce_creation_rules(owner, start_time, end_time)

    sale = FlashSale(
        owner=owner,
        title=title.strip(),
        description=description.strip() if description else "",
        start_time=start_time,
        end_time=end_time,
        delivery_zone=delivery_zone.strip() if delivery_zone else "",
        category=category or "",
        max_orders=max_orders,
        teasers=teasers or "",
        description_auto=description_auto,
        status=FlashSaleStatus.SCHEDULED,
    )
    if cover_image:
        sale.cover_image = cover_image
    sale.full_clean()
    sale.save()
    if description_auto:
        refresh_auto_description_safely(sale.pk)
        sale.refresh_from_db(fields=["description"])
    return sale


def save_sale_audio(*, sale: FlashSale, audio_file) -> FlashSale:
    """Attache un fichier audio de description a une vente."""
    validate_file_field(sale, "description_audio", audio_file)  # F-02 (pas de full_clean ici)
    sale.description_audio = audio_file
    sale.save(update_fields=["description_audio"])
    return sale


def update_flash_sale(*, sale: FlashSale, seller, **kwargs) -> FlashSale:
    """Met a jour une vente (seulement si scheduled)."""
    if sale.owner != seller:
        raise PermissionDenied("Cette vente ne vous appartient pas.")
    if sale.status not in (FlashSaleStatus.SCHEDULED,):
        raise ValidationError(
            "Une vente en cours ou terminée ne peut plus être modifiée."
        )

    allowed = {
        "title",
        "description",
        "start_time",
        "end_time",
        "delivery_zone",
        "category",
        "cover_image",
        "max_orders",
        "teasers",
        "description_auto",
    }
    new_start = kwargs.get("start_time", sale.start_time)
    new_end = kwargs.get("end_time", sale.end_time)
    # Horaires en base : le formulaire a deja ecrit les nouveaux sur `sale`.
    saved = FlashSale.objects.values("start_time", "end_time").get(pk=sale.pk)
    times_changed = (_to_minute(new_start), _to_minute(new_end)) != (
        _to_minute(saved["start_time"]),
        _to_minute(saved["end_time"]),
    )
    # La vente est deja comptee dans le quota mensuel : duree + limite du jour.
    enforce_creation_rules(
        seller, new_start, new_end, exclude_pk=sale.pk, quota=False, market=times_changed
    )

    for key, value in kwargs.items():
        if key in allowed:
            setattr(sale, key, value)

    sale.full_clean()
    sale.save()
    if sale.description_auto:  # la zone a pu changer
        sale_id = sale.pk
        transaction.on_commit(lambda: refresh_auto_description_safely(sale_id), robust=True)
    return sale


@transaction.atomic
def clone_flash_sale(
    *,
    sale: FlashSale,
    seller,
    start_time=None,
    end_time=None,
    overrides: dict | None = None,
) -> FlashSale:
    """Clone une vente et ses produits (sans commandes ni stock consomme).

    Sans `start_time` (bouton « Dupliquer ») : dates provisoires (J+1) et titre
    « Copie de ... ». Avec les dates (« Refaire ma derniere vente ») : titre et
    apercus repris, puis `overrides` (valeurs saisies sur l'ecran).
    La nouvelle vente est SCHEDULED. Elle est
    soumise aux memes regles qu'une creation (quota mensuel, 3 ventes/jour,
    duree), et revérifiées a l'ouverture (FlashSale.open_sale).
    """
    if sale.owner != seller:
        raise PermissionDenied("Cette vente ne vous appartient pas.")
    _ensure_shop_can_sell(seller)

    fields = {
        "title": f"Copie de {sale.title}",
        "description": sale.description,
        "description_auto": sale.description_auto,
        "delivery_zone": sale.delivery_zone,
        "category": sale.category,
        "max_orders": sale.max_orders,
    }
    if start_time is None:
        start_time, end_time = _copy_times(timezone.now())
    else:
        if start_time < timezone.now():
            raise ValidationError("La date de début ne peut pas être dans le passé.")
        fields.update(title=sale.title, teasers=sale.teasers)
        fields.update(overrides or {})
    cover_image = fields.pop("cover_image", None)
    enforce_creation_rules(seller, start_time, end_time)

    new_sale = FlashSale(
        owner=seller,
        start_time=start_time,
        end_time=end_time,
        status=FlashSaleStatus.SCHEDULED,
        **fields,
    )
    # Reutilise la meme image de couverture (pas de copie physique du fichier)
    if cover_image:
        new_sale.cover_image = cover_image
    elif sale.cover_image:
        new_sale.cover_image = sale.cover_image.name
    if sale.description_audio:
        new_sale.description_audio = sale.description_audio.name
    new_sale.save()

    # Relier la nouvelle vente aux MEMES produits du catalogue (le catalogue
    # est desormais reutilisable entre ventes : plus de duplication de
    # Product/ProductMedia ici, seulement le lien FlashSaleProduct, avec le
    # meme prix promo et le meme ordre que sur la vente d'origine).
    from products.models import FlashSaleProduct

    links = (
        FlashSaleProduct.objects.filter(flash_sale=sale, is_active=True)
        .select_related("product")
        .order_by("display_order")
    )
    for link in links:
        FlashSaleProduct.objects.create(
            flash_sale=new_sale,
            product=link.product,
            promo_price=link.promo_price,
            display_order=link.display_order,
            is_active=True,
        )

    if new_sale.description_auto:  # aussi sans produit : la phrase de livraison
        sale_id = new_sale.pk
        transaction.on_commit(lambda: refresh_auto_description_safely(sale_id), robust=True)
    return new_sale
