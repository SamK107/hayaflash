from django.apps import AppConfig


class FlashSalesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "flash_sales"

    def ready(self):
        from flash_sales import signals  # noqa: F401  (description automatique)
