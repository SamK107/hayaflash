from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify

from core.uploads import RandomUploadPath
from core.validators import AUDIO_VALIDATORS, IMAGE_VALIDATORS
from products import catalog_defaults


class Product(models.Model):
    """Produit du catalogue permanent d'un vendeur.

    Historiquement rattache directement a une FlashSale (champ `flash_sale`
    supprime par cette migration). Desormais reutilisable entre plusieurs
    ventes via la table de jonction `FlashSaleProduct`.
    """

    owner = models.ForeignKey(
        "accounts.SellerProfile",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="products_catalog",
        verbose_name="Vendeur",
        help_text=(
            "Nullable pour compat avec d'éventuelles lignes orphelines "
            "historiques (vente supprimée avant ce refactor) ; toujours "
            "renseigné pour les produits créés via l'application."
        ),
    )
    name = models.CharField(max_length=255, verbose_name="Nom du produit")
    description = models.TextField(blank=True, verbose_name="Description")
    price = models.DecimalField(
        max_digits=12,
        decimal_places=0,  # FCFA : unités entières, jamais de centimes
        default=Decimal("0"),
        verbose_name="Prix (FCFA)",
    )
    stock_initial = models.IntegerField(default=0, verbose_name="Stock initial")
    stock_available = models.IntegerField(default=0, verbose_name="Stock disponible")
    unit = models.CharField(
        max_length=50,
        default="piece",
        verbose_name="Unité",
        help_text="pièce, kg, lot, carton...",
    )
    characteristics = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Caractéristiques",
    )
    description_audio = models.FileField(
        upload_to=RandomUploadPath("audio/products"),
        validators=AUDIO_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Description vocale",
        help_text="Enregistrement audio de la description (WebM/OGG)",
    )
    display_order = models.IntegerField(default=0, verbose_name="Ordre d'affichage")
    is_active = models.BooleanField(default=True, verbose_name="Actif")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "-created_at"]
        verbose_name = "Produit"
        verbose_name_plural = "Produits"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock_available__gte=0),
                name="product_stock_available_non_negatif",
            ),
        ]
        indexes = [
            models.Index(fields=["owner", "is_active"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.owner_id})"

    @property
    def is_available(self):
        return self.is_active and self.stock_available > 0

    @property
    def stock_capacity(self):
        """Denominateur affiche : le stock initial, sauf apres une hausse de stock
        (le stock disponible depasse alors le stock initial)."""
        return max(self.stock_initial, self.stock_available)

    @property
    def images(self) -> list:
        """Photos du produit, la principale en tête. Lit `media.all()` (donc le
        prefetch s'il existe) : aucune requête de plus dans les listes."""
        photos = [
            m for m in self.media.all()
            if m.media_type == ProductMedia.MediaType.IMAGE and m.file
        ]
        return sorted(photos, key=lambda m: (not m.is_primary, m.order, m.pk))

    @property
    def primary_image(self):
        """La photo à montrer quand on n'en montre qu'une, ou None."""
        photos = self.images
        return photos[0] if photos else None

    @property
    def stock_percentage(self):
        if self.stock_initial == 0:
            return 0
        return int((self.stock_available / self.stock_capacity) * 100)


class ProductMedia(models.Model):
    class MediaType(models.TextChoices):
        IMAGE = "image", "Image"
        VIDEO = "video", "Vidéo"

    class Role(models.TextChoices):
        FRONT = "face", "Face"
        BACK = "dos", "Dos"
        DETAIL = "detail", "Détail"
        WORN = "porte", "Porté"
        FREE = "libre", "Libre"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="media",
        verbose_name="Produit",
    )
    media_type = models.CharField(
        max_length=10,
        choices=MediaType.choices,
        default=MediaType.IMAGE,
        verbose_name="Type",
    )
    file = models.ImageField(
        upload_to=RandomUploadPath("products/images"),
        validators=IMAGE_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Fichier image",
    )
    video_url = models.URLField(
        blank=True,
        verbose_name="URL vidéo",
        help_text="Lien YouTube, TikTok ou autre",
    )
    alt_text = models.CharField(max_length=200, blank=True, verbose_name="Texte alt")
    order = models.IntegerField(default=0, verbose_name="Ordre")
    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.FREE,
        db_default=Role.FREE,
        verbose_name="Vue",
    )
    is_primary = models.BooleanField(
        default=False, db_default=False, verbose_name="Photo principale"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Média produit"
        verbose_name_plural = "Médias produits"
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_primary=True),
                name="productmedia_une_seule_principale",
            ),
        ]

    def __str__(self):
        return f"Media #{self.order} - {self.product.name}"

    def save(self, *args, **kwargs):
        from core.services.image_optimize import is_pending_upload, resize_uploaded_image

        if self.media_type == self.MediaType.IMAGE and is_pending_upload(self.file):
            resize_uploaded_image(self.file)
        super().save(*args, **kwargs)


class ProductVariant(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
        verbose_name="Produit",
    )
    type = models.CharField(
        max_length=50,
        verbose_name="Type",
        help_text="couleur, taille, pointure...",
    )
    value = models.CharField(max_length=100, verbose_name="Valeur")
    stock = models.IntegerField(default=0, verbose_name="Stock variante")
    price_delta = models.DecimalField(
        max_digits=10,
        decimal_places=0,  # FCFA entiers
        default=0,
        verbose_name="Différence de prix",
    )

    class Meta:
        unique_together = ("product", "type", "value")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock__gte=0),
                name="productvariant_stock_non_negatif",
            ),
        ]
        verbose_name = "Variante"
        verbose_name_plural = "Variantes"

    def __str__(self):
        return f"{self.product.name} - {self.type}: {self.value}"


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        RESERVATION = "reservation", "Réservation (commande)"
        RELEASE = "release", "Libération (annulation)"
        CORRECTION = "correction", "Correction manuelle"
        INITIAL = "initial", "Stock initial"

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_movements",
        verbose_name="Produit",
    )
    order = models.ForeignKey(
        "orders.Order",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
        verbose_name="Commande",
    )
    quantity_change = models.IntegerField(
        verbose_name="Variation de stock",
        help_text="Négatif = sortie, positif = entrée",
    )
    movement_type = models.CharField(
        max_length=20,
        choices=MovementType.choices,
        verbose_name="Type de mouvement",
    )
    notes = models.TextField(blank=True, verbose_name="Notes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Mouvement de stock"
        verbose_name_plural = "Mouvements de stock"
        indexes = [
            models.Index(fields=["product", "created_at"]),
        ]

    def __str__(self):
        sign = "+" if self.quantity_change > 0 else ""
        return (
            f"{self.product.name} {sign}{self.quantity_change} ({self.movement_type})"
        )


class FlashSaleProduct(models.Model):
    """Lien entre une vente flash et un produit du catalogue vendeur.

    Permet de reutiliser un meme `Product` sur plusieurs ventes, avec un prix
    promo et un ordre d'affichage propres a chaque vente. Le stock reste gere
    sur `Product` (stock_initial/stock_available) : c'est un choix delibere,
    car `orders/services/create_order.py` decremente et verrouille le stock
    au niveau Product (pas question de dupliquer/fragmenter le stock reel
    entre ventes pour cette premiere iteration du catalogue).
    """

    flash_sale = models.ForeignKey(
        "flash_sales.FlashSale",
        on_delete=models.CASCADE,
        related_name="flash_sale_products",
        verbose_name="Vente flash",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="flash_sale_links",
        verbose_name="Produit",
    )
    promo_price = models.DecimalField(
        max_digits=12,
        decimal_places=0,  # FCFA entiers
        null=True,
        blank=True,
        verbose_name="Prix promo",
        help_text="Prix applique pour cette vente. Vide = prix catalogue (Product.price).",
    )
    display_order = models.IntegerField(default=0, verbose_name="Ordre d'affichage")
    is_active = models.BooleanField(
        default=True,
        verbose_name="Actif dans cette vente",
        help_text="Permet de retirer un produit d'une vente sans le retirer du catalogue.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("flash_sale", "product")]
        ordering = ["display_order", "-created_at"]
        verbose_name = "Produit de vente flash"
        verbose_name_plural = "Produits de vente flash"
        indexes = [
            models.Index(fields=["flash_sale", "is_active"]),
        ]

    def __str__(self):
        return f"{self.product.name} @ {self.flash_sale.title}"

    @property
    def effective_price(self):
        """Prix applique = promo_price si defini, sinon prix catalogue."""
        return self.promo_price if self.promo_price is not None else self.product.price

    @property
    def is_available(self):
        return (
            self.is_active
            and self.product.is_active
            and self.product.stock_available > 0
        )


OTHER_TYPE = "Autre"  # ajoute par le code a la fin de chaque famille
ICON_CHOICES = [(name, name) for name in catalog_defaults.ICONS]
OVERRIDE_CHOICES = [("", "Comme la famille"), ("oui", "Oui"), ("non", "Non")]


class ProductFamily(models.Model):
    """Famille d'articles proposee en images (lot E, corrections du 27/12)."""

    code = models.SlugField(max_length=60, unique=True, editable=False)
    name = models.CharField(max_length=40, verbose_name="Nom")
    icon = models.CharField(max_length=30, choices=ICON_CHOICES, default="package", verbose_name="Icône")
    for_whom = models.BooleanField(default=False, verbose_name="Pour qui")
    colors = models.BooleanField(default=True, verbose_name="Couleurs")
    position = models.PositiveIntegerField(default=100, verbose_name="Ordre")
    is_active = models.BooleanField(default=True, verbose_name="Active")

    class Meta:
        ordering = ["position", "pk"]
        verbose_name = "Famille d'articles"
        verbose_name_plural = "Familles d'articles"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:  # fixe a la creation : les produits le gardent
            base = slugify(self.name)[:50] or "famille"
            code, n = base, 2
            while ProductFamily.objects.filter(code=code).exists():
                code, n = f"{base}-{n}", n + 1
            self.code = code
        super().save(*args, **kwargs)


class ProductType(models.Model):
    family = models.ForeignKey(
        ProductFamily, on_delete=models.CASCADE, related_name="types", verbose_name="Famille"
    )
    # Identifiant enregistre dans Product.characteristics["type"] : un renommage
    # ne detache pas les produits existants.
    code = models.CharField(max_length=60, editable=False)
    name = models.CharField(max_length=40, verbose_name="Nom")
    plural = models.CharField(
        max_length=50, blank=True, verbose_name="Pluriel (ligne de produits)",
        help_text="Vide : le nom.",
    )
    icon = models.CharField(
        max_length=30, choices=ICON_CHOICES, blank=True, verbose_name="Icône",
        help_text="Vide : celle de la famille.",
    )
    for_whom = models.CharField(
        max_length=3, choices=OVERRIDE_CHOICES, blank=True, verbose_name="Pour qui"
    )
    colors = models.CharField(
        max_length=3, choices=OVERRIDE_CHOICES, blank=True, verbose_name="Couleurs"
    )
    sizes = models.CharField(
        max_length=20, choices=catalog_defaults.SIZE_CHOICES, blank=True, verbose_name="Tailles"
    )
    position = models.PositiveIntegerField(default=100, verbose_name="Ordre")
    is_active = models.BooleanField(default=True, verbose_name="Actif")

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["family", "code"], name="producttype_code_par_famille")
        ]
        verbose_name = "Type d'article"
        verbose_name_plural = "Types d'article"

    def __str__(self):
        return self.name

    def clean(self):
        if (self.name or "").strip().lower() == OTHER_TYPE.lower():
            raise ValidationError({"name": "« Autre » est déjà ajouté à chaque famille."})

    def save(self, *args, **kwargs):
        if not self.code:
            base = " ".join(self.name.split())[:50]
            code, n = base, 2
            while ProductType.objects.filter(code=code).exists():
                code, n = f"{base} {n}", n + 1
            self.code = code
        super().save(*args, **kwargs)
