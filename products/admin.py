from __future__ import annotations

from django.contrib import admin

from products.models import (
    FlashSaleProduct,
    Product,
    ProductFamily,
    ProductMedia,
    ProductType,
    ProductVariant,
    StockMovement,
)


class ProductMediaInline(admin.TabularInline):
    model = ProductMedia
    extra = 1
    fields = ("media_type", "file", "video_url", "alt_text", "role", "is_primary", "order")


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0
    fields = ("type", "value", "stock", "price_delta")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "owner",
        "price",
        "stock_available",
        "stock_initial",
        "unit",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "owner__business_name", "owner__seller_code")
    readonly_fields = ("created_at", "updated_at")
    inlines = [ProductMediaInline, ProductVariantInline]

    fieldsets = (
        (
            "Informations",
            {
                "fields": ("owner", "name", "description", "price", "unit"),
            },
        ),
        (
            "Stock",
            {
                "fields": (
                    "stock_initial",
                    "stock_available",
                    "display_order",
                    "is_active",
                ),
            },
        ),
        (
            "Caractéristiques",
            {
                "fields": ("characteristics",),
                "classes": ("collapse",),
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


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "quantity_change",
        "movement_type",
        "order",
        "created_at",
    )
    list_filter = ("movement_type",)
    search_fields = ("product__name",)
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"


@admin.register(FlashSaleProduct)
class FlashSaleProductAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "flash_sale",
        "promo_price",
        "display_order",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "flash_sale__status")
    search_fields = ("product__name", "flash_sale__title")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("flash_sale", "product")


class ProductTypeInline(admin.TabularInline):
    model = ProductType
    extra = 0
    fields = ("name", "plural", "icon", "for_whom", "colors", "sizes", "position", "is_active")
    can_delete = False  # retrait par desactivation


@admin.register(ProductFamily)
class ProductFamilyAdmin(admin.ModelAdmin):
    """Familles et types proposes a la vendeuse (lot E). On desactive, on ne
    supprime pas. Le type « Autre » est ajoute par le code."""

    list_display = ("row_label", "name", "icon", "for_whom", "colors", "position", "is_active")
    list_display_links = ("row_label",)
    list_editable = ("name", "icon", "for_whom", "colors", "position", "is_active")
    inlines = [ProductTypeInline]

    @admin.display(description="Types")
    def row_label(self, obj):
        return "Ouvrir"

    def has_delete_permission(self, request, obj=None):
        return False
