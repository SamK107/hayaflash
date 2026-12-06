from __future__ import annotations

from django.contrib import admin, messages
from django.template.response import TemplateResponse

from core.services.client_ip import get_client_ip_or_none
from orders.models import ClientConfirmationSettings, Order, OrderItem, PhoneUnblock, UnhonoredOrder
from orders.services.admin_cancel import AdminCancelError, cancel_pending_order


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = (
        "product",
        "product_name_snapshot",
        "price_snapshot",
        "quantity",
    )
    autocomplete_fields = ("product",)

    def has_add_permission(self, request, obj=None) -> bool:
        return False


@admin.register(ClientConfirmationSettings)
class ClientConfirmationSettingsAdmin(admin.ModelAdmin):
    """SPEC_06 D2 : délai de confirmation, réglable sans redéploiement (une seule ligne)."""

    list_display = ("__str__", "updated_at")

    def has_add_permission(self, request) -> bool:
        return super().has_add_permission(request) and not ClientConfirmationSettings.objects.exists()

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "client_request_id",
        "status",
        "customer_name",
        "customer_phone",
        "flash_sale",
        "product",
        "buyer",
        "client_confirmation",
        "created_at",
    )
    list_filter = ("status", "client_confirmation", "flash_sale")
    search_fields = (
        "client_request_id",
        "customer_name",
        "customer_phone",
        "flash_sale__title",
    )
    autocomplete_fields = ("flash_sale", "product", "buyer")
    readonly_fields = (
        "created_at",
        "updated_at",
        "product",
        "buyer",
        "client_confirmation",
        "client_confirmed_at",
        "client_confirmation_deadline",
        "payment_phone_snapshot",
    )
    inlines = [OrderItemInline]
    actions = ["cancel_and_release_stock"]

    @admin.action(description="Annuler et libérer le stock (motif obligatoire)", permissions=["change"])
    def cancel_and_release_stock(self, request, queryset):
        """Commandes « En attente » seulement ; page de motif, puis application."""
        if request.POST.get("apply"):
            reason = request.POST.get("reason", "")
            if not reason.strip():
                messages.error(request, "Le motif est obligatoire : aucune commande modifiée.")
                return None
            done = 0
            ip = get_client_ip_or_none(request)
            for order in queryset:
                try:
                    cancel_pending_order(order.pk, actor=request.user, reason=reason, ip=ip)
                    done += 1
                except AdminCancelError as exc:
                    messages.error(request, f"Commande n° {order.pk} : {exc}")
            if done:
                messages.success(request, f"[OK] {done} commande(s) annulée(s), stock rendu.")
            return None
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Annuler et libérer le stock",
            "orders": list(queryset),
        }
        return TemplateResponse(request, "admin/orders/order/cancel_form.html", context)


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "product",
        "product_name_snapshot",
        "price_snapshot",
        "quantity",
    )
    list_filter = ("order__flash_sale",)
    search_fields = ("product_name_snapshot", "order__client_request_id")
    autocomplete_fields = ("order", "product")
    readonly_fields = (
        "product_name_snapshot",
        "price_snapshot",
        "quantity",
    )


@admin.register(UnhonoredOrder)
class UnhonoredOrderAdmin(admin.ModelAdmin):
    """Commandes non honorées (F-59). Action : débloquer globalement les numéros choisis."""

    list_display = ("id", "order", "phone_key", "seller", "created_at")
    list_filter = ("seller",)
    search_fields = ("phone_key", "order__customer_phone", "order__customer_name")
    readonly_fields = ("order", "phone_key", "seller", "created_at")
    actions = ["unblock_selected_phones"]

    def has_add_permission(self, request) -> bool:
        return False

    @admin.action(description="Débloquer les numéros sélectionnés (toutes les boutiques)")
    def unblock_selected_phones(self, request, queryset):
        from orders.services.unhonored import unblock_phone

        keys = set(queryset.values_list("phone_key", flat=True))
        for key in keys:
            unblock_phone(key, by_user=request.user, seller=None)
        self.message_user(request, f"{len(keys)} numéro(s) débloqué(s) pour toutes les boutiques.")


@admin.register(PhoneUnblock)
class PhoneUnblockAdmin(admin.ModelAdmin):
    list_display = ("id", "phone_key", "seller", "created_by", "created_at")
    list_filter = ("seller",)
    search_fields = ("phone_key",)
    readonly_fields = ("created_at",)
