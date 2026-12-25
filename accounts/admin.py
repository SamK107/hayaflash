from __future__ import annotations

from datetime import timedelta

from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, OuterRef, Subquery
from django.utils import timezone
from django.template.response import TemplateResponse
from django.utils.html import format_html

from accounts.services.login_phone import change_login_phone
from accounts.services.payment_number import record_payment_phone_change
from accounts.services.signup import mark_handled, to_handle_q
from accounts.services.suspension import SuspensionError, reactivate_shop, suspend_shop
from core.services.client_ip import get_client_ip

from .models import SellerProfile, ShopReport, SignupOrigin, User


# « Is active » d'une boutique ne se modifie que par les actions de suspension :
# elles exigent un motif et ecrivent AuditLog (accounts/services/suspension.py).
SHOP_ACTIVE_HELP = (
    "Lecture seule. Pour changer cet état, allez dans la liste des boutiques et utilisez "
    "l'action « Suspendre la boutique » ou « Réactiver la boutique » (motif obligatoire, "
    "journal d'audit)."
)


class SellerProfileInline(admin.StackedInline):
    model = SellerProfile
    extra = 0
    can_delete = False
    max_num = 1
    readonly_fields = ("is_active", "payment_phone", "payment_phone_changed_at", "signup_origin", "handled_at")

    def get_formset(self, request, obj=None, **kwargs):
        kwargs["help_texts"] = {"is_active": SHOP_ACTIVE_HELP}
        return super().get_formset(request, obj, **kwargs)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ("phone",)

    list_display = (
        "phone",
        "display_name",
        "is_staff",
        "is_active",
        "is_phone_verified",
        "date_joined",
    )

    list_filter = ("is_active", "is_staff", "is_phone_verified")

    search_fields = ("phone", "display_name", "email")

    readonly_fields = ("date_joined", "updated_at")

    inlines = [SellerProfileInline]
    actions = ["change_phone"]

    @admin.action(description="Changer le numéro de connexion (identité vérifiée)", permissions=["change"])
    def change_phone(self, request, queryset):
        """SPEC_06 F3.4 : un seul compte, motif obligatoire, journal d'audit. Aucun envoi."""
        if queryset.count() != 1:
            messages.error(request, "Sélectionnez un seul compte.")
            return None
        user = queryset.first()
        error = ""
        if request.POST.get("apply"):
            ip = get_client_ip(request)
            try:
                warnings = change_login_phone(
                    user,
                    request.POST.get("new_phone", ""),
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                    ip=None if ip in ("", "unknown") else ip,
                )
            except (ValidationError, PermissionDenied) as exc:
                error = " ".join(getattr(exc, "messages", [str(exc)]))
            else:
                messages.success(request, "[OK] Numéro de connexion modifié.")
                for warning in warnings:
                    messages.warning(request, warning)
                return None
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Changer le numéro de connexion",
            "target": user,
            "error": error,
            "new_phone": request.POST.get("new_phone", ""),
            "reason": request.POST.get("reason", ""),
        }
        return TemplateResponse(request, "admin/accounts/user/change_phone_form.html", context)

    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        (
            "Profile",
            {"fields": ("display_name", "email", "is_phone_verified")},
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            "Important dates",
            {"fields": ("last_login", "date_joined", "updated_at")},
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone", "display_name", "password1", "password2"),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields + ("phone",)
        return self.readonly_fields

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related("seller_profile")

    def save_formset(self, request, form, formset, change):
        # Boutique ajoutee depuis la fiche utilisateur : creee par l'equipe.
        if formset.model is SellerProfile:
            for inline_form in formset.forms:
                if inline_form.instance._state.adding:
                    inline_form.instance.signup_origin = SignupOrigin.TEAM
        super().save_formset(request, form, formset, change)


# ── Actions simulation abonnement (depuis la liste vendeurs) ──────────────────

def _seller_set_plan(plan_key, label, days):
    def action(modeladmin, request, queryset):
        from subscriptions.models import Plan, Subscription
        expires = timezone.now() + timedelta(days=days) if days else None
        count = 0
        for profile in queryset.select_related("user"):
            sub, _ = Subscription.objects.get_or_create(
                seller=profile,
                defaults={"plan": Plan.FREE},
            )
            sub.plan = plan_key
            sub.expires_at = expires
            sub.save(update_fields=["plan", "expires_at", "updated_at"])
            count += 1
        suffix = f"{days} jours" if days else "perpetuel"
        messages.success(
            request,
            f"[OK] {count} vendeur(s) passe(s) en plan {label} ({suffix}) -- simulation.",
        )

    action.__name__ = f"seller_plan_{plan_key}"
    action.short_description = (
        f"[Simulation] Plan {label} ({days}j)" if days else f"[Simulation] Plan {label} (perpetuel)"
    )
    return action


_action_free   = _seller_set_plan("free",   "Gratuit", None)
_action_medium = _seller_set_plan("medium", "Medium",  90)
_action_pro    = _seller_set_plan("pro",    "Pro",     90)


def _suspension_action(*, active: bool):
    """Suspendre / reactiver des boutiques. Motif obligatoire, page de confirmation, AuditLog."""
    label = "Réactiver" if active else "Suspendre"
    service = reactivate_shop if active else suspend_shop
    template = "admin/accounts/sellerprofile/suspension_form.html"

    def action(modeladmin, request, queryset):
        if request.POST.get("apply"):
            reason = request.POST.get("reason", "")
            if not reason.strip():
                messages.error(request, "Le motif est obligatoire : aucune boutique modifiée.")
                return None
            ip = get_client_ip(request)
            ip = None if ip in ("", "unknown") else ip
            done = 0
            for shop in queryset:
                try:
                    service(shop, actor=request.user, reason=reason, ip=ip)
                    done += 1
                except SuspensionError as exc:
                    messages.error(request, f"{shop.business_name or shop.seller_code} : {exc}")
            if done:
                verb = "réactivée(s)" if active else "suspendue(s)"
                messages.success(request, f"[OK] {done} boutique(s) {verb}.")
            return None
        context = {
            **modeladmin.admin_site.each_context(request),
            "opts": modeladmin.model._meta,
            "title": f"{label} la boutique",
            "label": label,
            "active": active,
            "shops": list(queryset),
            "selected": request.POST.getlist(helpers.ACTION_CHECKBOX_NAME),
            "action_name": action.__name__,
        }
        return TemplateResponse(request, template, context)

    action.__name__ = "reactivate_shops" if active else "suspend_shops"
    action.short_description = f"{label} la boutique (motif obligatoire)"
    return action


_action_suspend   = _suspension_action(active=False)
_action_reactivate = _suspension_action(active=True)


class ToHandleFilter(admin.SimpleListFilter):
    title = "prise en charge"
    parameter_name = "a_traiter"

    def lookups(self, request, model_admin):
        return (("1", "À prendre en charge"),)

    def queryset(self, request, queryset):
        return queryset.filter(to_handle_q()) if self.value() == "1" else queryset


@admin.action(description="Marquer comme prise en charge", permissions=["change"])
def mark_shops_handled(modeladmin, request, queryset):
    done = mark_handled(queryset, actor=request.user, request=request)
    messages.success(request, f"[OK] {done} boutique(s) marquée(s) comme prise(s) en charge.")


@admin.register(SellerProfile)
class SellerProfileAdmin(admin.ModelAdmin):
    list_display  = ("seller_code", "user", "business_name", "signup_origin", "handled_at", "current_plan", "is_active", "is_house_shop", "trust_level", "payment_phone_info", "reports_count", "assisted_entry")
    list_filter   = (ToHandleFilter, "signup_origin", "is_active", "is_house_shop", "trust_level")
    search_fields = ("seller_code", "business_name", "user__phone", "user__display_name")
    actions = [mark_shops_handled, _action_free, _action_medium, _action_pro, _action_suspend, _action_reactivate]
    readonly_fields = ("is_active", "payment_phone_changed_at", "signup_origin", "handled_at")

    def save_model(self, request, obj, form, change):
        """Alertes : une boutique ajoutee ici est d'origine « equipe ». SPEC_06 F3.3 : un numero
        de paiement modifie ici est date et trace."""
        if not change:
            obj.signup_origin = SignupOrigin.TEAM
        old = ""
        if change and "payment_phone" in form.changed_data:
            old = SellerProfile.objects.filter(pk=obj.pk).values_list("payment_phone", flat=True).first() or ""
        super().save_model(request, obj, form, change)
        if "payment_phone" in form.changed_data and old != obj.payment_phone:
            record_payment_phone_change(obj, old, actor=request.user)

    @admin.display(description="Numéro de paiement", ordering="payment_phone_changed_at")
    def payment_phone_info(self, obj):
        if obj.payment_phone_changed_at:
            return f"modifié le {timezone.localtime(obj.payment_phone_changed_at):%d/%m/%Y %H:%M}"
        return "—"

    def get_form(self, request, obj=None, change=False, **kwargs):
        kwargs["help_texts"] = {"is_active": SHOP_ACTIVE_HELP}
        return super().get_form(request, obj, change=change, **kwargs)

    @admin.display(description="Signalements", ordering="_reports_count")
    def reports_count(self, obj):
        count = getattr(obj, "_reports_count", None)
        if count is None:
            count = obj.shop_reports.count()
        if not count:
            return 0
        from django.urls import reverse

        url = reverse("admin:accounts_shopreport_changelist") + f"?shop__id__exact={obj.pk}"
        return format_html('<a href="{}">{}</a>', url, count)

    @admin.display(description="Plan actuel")
    def current_plan(self, obj):
        try:
            sub = obj.subscription
        except Exception:
            return "—"
        colors = {"free": "#6B7280", "medium": "#5B2EFF", "pro": "#FF4D2E"}
        color = colors.get(sub.plan, "#6B7280")
        # format_html (allow_tags n'existe plus depuis Django 2.0 : le HTML
        # s'affichait en texte brut).
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:9999px;font-size:.72rem;font-weight:700;">{}</span>',
            color,
            sub.get_plan_display().upper(),
        )

    @admin.display(description="Saisie assistée")
    def assisted_entry(self, obj):
        from django.urls import reverse

        return format_html(
            '<a href="{}">Créer une vente pour cette boutique</a>',
            reverse("assist:start", args=[obj.pk]),
        )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("user")
            .prefetch_related("subscription")
            .annotate(_reports_count=Count("shop_reports", distinct=True))
        )


@admin.register(ShopReport)
class ShopReportAdmin(admin.ModelAdmin):
    """Signalements de cliente. Lecture seule sauf statut et note interne ; aucun envoi automatique."""

    list_display = ("created_at", "shop", "reason", "status", "shop_reports_total")
    list_filter = ("status", "reason", ("shop", admin.RelatedOnlyFieldListFilter))
    search_fields = ("shop__business_name", "shop__seller_code", "message")
    list_select_related = ("shop",)
    readonly_fields = ("shop", "reason", "message", "contact", "created_at")
    fields = ("shop", "reason", "message", "contact", "created_at", "status", "internal_note")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        totals = (
            ShopReport.objects.filter(shop_id=OuterRef("shop_id"))
            .values("shop_id")
            .annotate(n=Count("id"))
            .values("n")
        )
        return super().get_queryset(request).annotate(_shop_total=Subquery(totals))

    @admin.display(description="Signalements (boutique)")
    def shop_reports_total(self, obj):
        return obj._shop_total
