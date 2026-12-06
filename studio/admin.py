from django.contrib import admin

from .models import ShopBrandKit, StudioAsset, StudioCreation, StudioJob, StudioSettings


@admin.register(StudioSettings)
class StudioSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__", "daily_limit_per_shop", "max_batch")

    def has_add_permission(self, request):
        return not StudioSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StudioJob)
class StudioJobAdmin(admin.ModelAdmin):
    list_display = ("id", "shop", "status", "duration_ms", "created_at")
    list_filter = ("status",)
    readonly_fields = ("created_at", "started_at", "finished_at")


admin.site.register(ShopBrandKit)
admin.site.register(StudioAsset)
admin.site.register(StudioCreation)
