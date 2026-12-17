"""HayaStudio V1 : modeles (SPEC_09 §5). Migrations additives uniquement."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from core.uploads import RandomUploadPath
from core.validators import IMAGE_VALIDATORS


class Fmt(models.TextChoices):
    SQUARE = "1:1", "Carré 1:1"
    PORTRAIT = "4:5", "Portrait 4:5"
    STORY = "9:16", "Story 9:16"


class Background(models.TextChoices):
    WHITE = "white", "Blanc"
    COLOR = "color", "Couleur"
    BRAND = "brand", "Couleur de la boutique"


class StudioSettings(models.Model):
    """Reglages modifiables en admin (une seule ligne, `get()`)."""

    daily_limit_per_shop = models.PositiveIntegerField(
        default=30, verbose_name="Traitements par boutique et par jour"
    )
    max_batch = models.PositiveIntegerField(default=50, verbose_name="Photos par lot (max)")

    class Meta:
        verbose_name = "Réglages HayaStudio"
        verbose_name_plural = "Réglages HayaStudio"

    def __str__(self) -> str:
        return "Réglages HayaStudio"

    @classmethod
    def get(cls) -> "StudioSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ShopBrandKit(models.Model):
    class Font(models.TextChoices):
        POPPINS = "poppins", "Poppins"
        INTER = "inter", "Inter"
        DISPLAY = "display", "Affiche (Poppins noir)"

    shop = models.OneToOneField(
        "accounts.SellerProfile", on_delete=models.CASCADE, related_name="studio_brand"
    )
    primary_color = models.CharField(max_length=7, default="#FF4D2E", verbose_name="Couleur principale")
    logo = models.ImageField(
        upload_to=RandomUploadPath("studio/logos"),
        validators=IMAGE_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Logo",
    )
    font = models.CharField(max_length=12, choices=Font.choices, default=Font.POPPINS, verbose_name="Police")
    default_background = models.CharField(
        max_length=8, choices=Background.choices, default=Background.WHITE, verbose_name="Fond par défaut"
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Charte {self.shop_id}"


class StudioAsset(models.Model):
    """Photo originale importee. Jamais modifiee ni supprimee par un traitement."""

    shop = models.ForeignKey("accounts.SellerProfile", on_delete=models.CASCADE, related_name="studio_assets")
    original = models.ImageField(
        upload_to=RandomUploadPath("studio/originals"), validators=IMAGE_VALIDATORS
    )
    original_name = models.CharField(max_length=120, blank=True)
    batch = models.UUIDField(null=True, blank=True, db_index=True, help_text="Lot d'import (mode lot).")
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    product = models.ForeignKey(
        "products.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["shop", "-created_at"])]

    def __str__(self) -> str:
        return f"Photo {self.pk} ({self.original_name})"


class StudioJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En attente"
        PROCESSING = "processing", "En cours"
        DONE = "done", "Terminé"
        FAILED = "failed", "Échec"

    asset = models.ForeignKey(StudioAsset, on_delete=models.CASCADE, related_name="jobs")
    shop = models.ForeignKey("accounts.SellerProfile", on_delete=models.CASCADE, related_name="studio_jobs")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    params = models.JSONField(default=dict, blank=True)
    error_message = models.CharField(max_length=300, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["shop", "-created_at"])]


class StudioCreation(models.Model):
    @property
    def warning_message(self) -> str:
        from .services.quality import WARNING_MESSAGE

        return WARNING_MESSAGE if self.quality_warning else ""

    class Kind(models.TextChoices):
        PHOTO = "photo", "Photo traitée"
        POSTER = "poster", "Affiche"

    class Review(models.TextChoices):
        PENDING = "pending", "À valider"
        KEPT = "kept", "Gardée"
        IGNORED = "ignored", "Ignorée"

    class Poster(models.TextChoices):
        PRICE = "price", "Produit + prix"
        PROMO = "promo", "Promo (prix barré)"
        FLASH = "flash", "Vente flash"
        NEW = "new", "Nouveauté"
        GRID = "grid", "Planche 4 produits"

    shop = models.ForeignKey("accounts.SellerProfile", on_delete=models.CASCADE, related_name="studio_creations")
    asset = models.ForeignKey(StudioAsset, on_delete=models.CASCADE, related_name="creations")
    job = models.ForeignKey(StudioJob, null=True, blank=True, on_delete=models.SET_NULL, related_name="creations")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PHOTO)
    image = models.ImageField(upload_to=RandomUploadPath("studio/creations"))
    fmt = models.CharField(max_length=4, choices=Fmt.choices, default=Fmt.SQUARE)
    poster = models.CharField(max_length=8, choices=Poster.choices, blank=True)
    review = models.CharField(max_length=8, choices=Review.choices, default=Review.PENDING)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    quality_warning = models.BooleanField(
        default=False, db_default=False, help_text="Detourage douteux : avertir, ne jamais bloquer."
    )
    cutout_ok = models.BooleanField(default=True, help_text="Faux : l'original a ete conserve (detourage rate).")
    product = models.ForeignKey(
        "products.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    sale = models.ForeignKey(
        "flash_sales.FlashSale", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Vente annoncee par une affiche « Vente flash » : sert a partager son lien.",
    )
    applied_media = models.ForeignKey(
        "products.ProductMedia", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=["shop", "-created_at"])]
