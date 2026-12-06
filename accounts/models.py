from __future__ import annotations

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from core.choices import SaleCategory
from core.uploads import RandomUploadPath
from core.validators import IMAGE_VALIDATORS


phone_validator = RegexValidator(
    regex=r"^\+?[1-9]\d{7,14}$",
    message="Phone number must be in international format.",
)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone: str, password: str | None = None, **extra_fields):
        if not phone:
            raise ValueError("The phone field is required.")

        if not extra_fields.get("display_name"):
            raise ValueError("display_name is required.")

        phone = self.normalize_phone(phone)

        user = self.model(
            phone=phone, display_name=extra_fields.pop("display_name"), **extra_fields
        )

        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        if not extra_fields.get("display_name"):
            extra_fields["display_name"] = "Admin"

        return self.create_user(phone=phone, password=password, **extra_fields)

    @staticmethod
    def normalize_phone(phone: str) -> str:
        return phone.strip().replace(" ", "")


class User(AbstractBaseUser, PermissionsMixin):
    phone = models.CharField(
        max_length=16,
        unique=True,
        validators=[phone_validator],
        help_text="E.164 phone number used for authentication.",
    )
    email = models.EmailField(blank=True)
    display_name = models.CharField(max_length=150)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)

    date_joined = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["display_name"]

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self) -> str:
        return self.display_name or self.phone


class SignupOrigin(models.TextChoices):
    """D'où vient la boutique. Posée à la création, jamais devinée après coup."""

    DIRECT = "direct", "Inscription directe"
    PARTNER_LINK = "partner_link", "Lien partenaire"
    PARTNER_CODE = "partner_code", "Code partenaire"
    RESELLER_INVITE = "reseller_invite", "Invitation grossiste"
    TEAM = "team", "Créée par l'équipe"
    UNKNOWN = "unknown", "Inconnue"


class SellerProfile(models.Model):
    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="seller_profile",
    )
    seller_code = models.CharField(max_length=20, unique=True, editable=False)
    public_slug = models.SlugField(
        max_length=80,
        unique=True,
        blank=True,
        db_index=True,
        help_text="Public URL slug for seller storefront (/s/<slug>/).",
    )
    business_name = models.CharField(
        max_length=160, blank=True, verbose_name="Nom commercial"
    )
    bio = models.TextField(blank=True, verbose_name="Biographie")
    avatar = models.ImageField(
        upload_to=RandomUploadPath("sellers/avatars"),
        validators=IMAGE_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Photo de profil",
    )
    delivery_zones = models.CharField(
        max_length=500,
        blank=True,
        verbose_name="Zones de livraison",
        help_text="Ex: Bamako, Kati, Koulikoro",
    )
    category = models.CharField(
        max_length=20,
        choices=SaleCategory.choices,
        blank=True,
        verbose_name="Type de produits",
        help_text="Catégorie par défaut de vos ventes (modifiable vente par vente).",
    )
    class TrustLevel(models.IntegerChoices):
        UNVERIFIED = 0, "Non vérifiée"
        BASIC = 1, "Vérifiée (basique)"
        REINFORCED = 2, "Vérifiée (renforcée)"

    # db_default : un retour arriere du code (sans retour des migrations) ne doit
    # pas casser les inscriptions.
    signup_origin = models.CharField(
        max_length=20,
        choices=SignupOrigin.choices,
        default=SignupOrigin.UNKNOWN,
        db_default=SignupOrigin.UNKNOWN.value,
        db_index=True,
        verbose_name="Origine",
    )
    handled_at = models.DateTimeField(null=True, blank=True, verbose_name="Prise en charge le")
    is_active = models.BooleanField(default=True)
    # SPEC_06 F2 : boutique creee par l'equipe pour le pilote. Admin seulement.
    is_house_shop = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Boutique maison",
        help_text="Boutique de l'équipe HayaFlash : aucun message envoyé, aucun paiement d'abonnement.",
    )
    # SPEC_06 F3 : numero qui recoit les paiements des clientes (facultatif).
    payment_phone = models.CharField(
        max_length=16,
        blank=True,
        default="",
        db_default="",
        validators=[phone_validator],
        verbose_name="Numéro qui reçoit les paiements des clientes",
    )
    payment_phone_changed_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Numéro de paiement modifié le"
    )
    # Niveau de confiance : equipe seulement (aucun badge public). Migration 0009 :
    # les boutiques existantes passent au niveau 1, les nouvelles au niveau 0.
    trust_level = models.PositiveSmallIntegerField(
        choices=TrustLevel.choices,
        default=TrustLevel.UNVERIFIED,
        verbose_name="Niveau de confiance",
        help_text="0 non vérifiée, 1 vérifiée, 2 vérifiée renforcée. Visible par l'équipe seulement.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["seller_code"]

    def __str__(self) -> str:
        return f"{self.seller_code} - {self.user}"

    def save(self, *args, **kwargs):
        if not self.seller_code:
            from accounts.services.seller_codes import generate_unique_seller_code

            self.seller_code = generate_unique_seller_code(type(self))
        if not self.public_slug:
            from accounts.services.slugs import generate_unique_seller_public_slug

            self.public_slug = generate_unique_seller_public_slug(self)

        from core.services.image_optimize import is_pending_upload, resize_uploaded_image

        if is_pending_upload(self.avatar):
            resize_uploaded_image(self.avatar)

        super().save(*args, **kwargs)


class ShopReport(models.Model):
    """Signalement d'une boutique par une cliente (formulaire public, sans compte).

    Aucun envoi automatique : l'équipe lit, traite, classe. Jamais supprimé :
    la boutique est protégée (PROTECT) tant qu'un signalement existe.
    """

    class Reason(models.TextChoices):
        NOT_CONFORM = "not_conform", "Produit non conforme"
        NOT_DELIVERED = "not_delivered", "Non livré"
        SCAM_SUSPECTED = "scam_suspected", "Arnaque suspectée"
        OTHER = "other", "Autre"

    class Status(models.TextChoices):
        NEW = "new", "Nouveau"
        HANDLED = "handled", "Traité"
        CLOSED = "closed", "Classé"

    shop = models.ForeignKey(
        SellerProfile,
        on_delete=models.PROTECT,
        related_name="shop_reports",
        verbose_name="Boutique",
    )
    reason = models.CharField(max_length=20, choices=Reason.choices, verbose_name="Motif")
    message = models.CharField(max_length=500, blank=True, verbose_name="Message")
    contact = models.CharField(max_length=120, blank=True, verbose_name="Contact (facultatif)")
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
        verbose_name="Statut",
    )
    internal_note = models.TextField(blank=True, verbose_name="Note interne (équipe)")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="Date")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Signalement de boutique"
        verbose_name_plural = "Signalements de boutiques"

    def __str__(self) -> str:
        return f"Signalement {self.pk} · {self.shop_id} · {self.get_reason_display()}"
