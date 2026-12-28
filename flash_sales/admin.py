from __future__ import annotations

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.forms.models import BaseInlineFormSet

from flash_sales.models import (
    FlashSale,
    FlashSaleStatus,
    MarketSettings,
    MarketWindow,
    SaleHeadline,
)
from flash_sales.services.headlines import record_typed_title
from flash_sales.services.description import (
    assisted_sale_enabled,
    refresh_auto_description_safely,
)
from flash_sales.services.rules import (
    SaleRuleError,
    check_shop_can_open,
    enforce_creation_rules,
)
from flash_sales.services.market_windows import DEFAULT_WINDOWS
from products.models import FlashSaleProduct


class FlashSaleProductFormSet(BaseInlineFormSet):
    """Vente assistee : pas de passage a « En cours » sans produit actif (lignes
    telles qu'elles seront apres cet enregistrement)."""

    def clean(self):
        super().clean()
        sale = self.instance
        if not assisted_sale_enabled() or sale.status != FlashSaleStatus.LIVE:
            return
        if sale.pk and FlashSale.objects.filter(pk=sale.pk, status=FlashSaleStatus.LIVE).exists():
            return  # deja en cours : rien ne change
        for form in self.forms:
            data = getattr(form, "cleaned_data", None) or {}
            if data.get("DELETE") or not data.get("is_active"):
                continue
            product = data.get("product")
            if product is not None and product.is_active:
                return
        raise ValidationError("Impossible de mettre en cours une vente sans produit actif.")


class FlashSaleProductInline(admin.TabularInline):
    formset = FlashSaleProductFormSet
    model = FlashSaleProduct
    extra = 0
    fields = ("product", "promo_price", "display_order", "is_active")
    autocomplete_fields = ("product",)
    show_change_link = True


class FlashSaleAdminForm(forms.ModelForm):
    """Applique les regles metier (quota mensuel, 3 ventes/jour, duree 2 h) a
    l'admin, via la MEME fonction que tous les autres chemins (F-46).

    Verifie a la creation, et a la modification uniquement quand un champ
    controle change (vendeur, dates) ou que la vente est forcee a LIVE : corriger
    un titre ou une zone reste possible meme si le vendeur est deja hors quota.
    """

    class Meta:
        model = FlashSale
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        owner = cleaned.get("owner")
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        if not (owner and start and end):
            return cleaned  # erreurs de champ deja signalees

        pk = self.instance.pk
        # Plages du marche : a la creation, ou quand les horaires changent.
        market = pk is None or bool({"start_time", "end_time"} & set(self.changed_data))
        if pk is None:
            quota = True
        else:
            changed = set(self.changed_data)
            owner_changed = "owner" in changed
            went_live = (
                "status" in changed and cleaned.get("status") == FlashSaleStatus.LIVE
            )
            if not (owner_changed or went_live or {"start_time", "end_time"} & changed):
                return cleaned
            # Vente deja comptee dans le quota de son vendeur, sauf changement
            # de vendeur ; a LIVE, memes regles qu'a l'ouverture (open_sale).
            quota = owner_changed or went_live
        try:
            if pk is not None and "status" in self.changed_data and cleaned.get("status") == FlashSaleStatus.LIVE:
                check_shop_can_open(owner)
            enforce_creation_rules(
                owner, start, end, exclude_pk=pk, quota=quota, market=market
            )
        except SaleRuleError as exc:
            raise ValidationError(exc.messages) from exc
        return cleaned


@admin.register(MarketWindow)
class MarketWindowAdmin(admin.ModelAdmin):
    """Grille des plages, modifiable dans la liste (spec lot B § 7.8)."""

    _COLUMNS = ("start_time", "end_time", "proposed_time", *MarketWindow.DAY_FIELDS, "is_active")
    list_display = ("row_label", *_COLUMNS)
    list_display_links = ("row_label",)
    list_editable = _COLUMNS

    @admin.display(description="Plage")
    def row_label(self, obj):
        return "Ouvrir"

    def changelist_view(self, request, extra_context=None):
        # Grille vide : on montre les valeurs de depart, qui s'appliquent deja.
        if (
            request.method == "GET"
            and self.has_add_permission(request)
            and not MarketWindow.objects.exists()
        ):
            MarketWindow.objects.bulk_create(
                MarketWindow(start_time=w.start, end_time=w.end, proposed_time=w.proposed)
                for w in DEFAULT_WINDOWS
            )
        return super().changelist_view(request, extra_context)


@admin.register(MarketSettings)
class MarketSettingsAdmin(admin.ModelAdmin):
    """Une seule ligne : la case « Marché libre 24 h/24 »."""

    list_display = ("row_label", "free_market")
    list_display_links = ("row_label",)
    list_editable = ("free_market",)

    @admin.display(description="Réglage")
    def row_label(self, obj):
        return str(obj)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if self.has_change_permission(request):
            MarketSettings.objects.get_or_create(pk=1)
        return super().changelist_view(request, extra_context)


@admin.register(SaleHeadline)
class SaleHeadlineAdmin(admin.ModelAdmin):
    """Liste des accroches, modifiable dans la liste (spec lot F § 4 et § 8.3).

    Types : aucun coche = tous les types.
    """

    _COLUMNS = (
        "text",
        "condition",
        "for_women",
        "date_from",
        "date_to",
        *SaleHeadline.TYPE_FIELDS,
        "position",
        "is_active",
    )
    list_display = ("row_label", *_COLUMNS)
    list_display_links = ("row_label",)
    list_editable = _COLUMNS
    list_filter = ("is_active", "condition")
    search_fields = ("text",)

    @admin.display(description="Fiche")
    def row_label(self, obj):
        return "Ouvrir"


@admin.register(FlashSale)
class FlashSaleAdmin(admin.ModelAdmin):
    form = FlashSaleAdminForm
    list_display = (
        "title",
        "owner",
        "status",
        "start_time",
        "end_time",
        "delivery_zone",
        "is_live_display",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = (
        "title",
        "owner__business_name",
        "owner__seller_code",
        "public_slug",
    )
    date_hierarchy = "start_time"
    readonly_fields = ("public_slug", "created_at", "updated_at")
    inlines = (FlashSaleProductInline,)

    fieldsets = (
        (
            "Informations",
            {
                "fields": ("title", "description", "cover_image", "public_slug"),
            },
        ),
        (
            "Planification",
            {
                "fields": ("owner", "start_time", "end_time", "status"),
            },
        ),
        (
            "Parametres",
            {
                "fields": ("delivery_zone", "max_orders"),
            },
        ),
        (
            "Dates",
            {
                "fields": ("created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        # Texte modifie ici : la vente ne suit plus ses produits ; vide : elle
        # les suit de nouveau (lot B).
        if change and "description" in form.changed_data:
            obj.description_auto = assisted_sale_enabled() and not obj.description.strip()
        super().save_model(request, obj, form, change)
        if "title" in form.changed_data:
            record_typed_title(obj)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if form.instance.description_auto:  # zone ou produits modifies
            sale_id = form.instance.pk
            transaction.on_commit(lambda: refresh_auto_description_safely(sale_id), robust=True)

    @admin.display(description="Fenetre active", boolean=True)
    def is_live_display(self, obj):
        return obj.is_live()
