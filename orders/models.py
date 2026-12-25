from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class OrderStatus(models.TextChoices):
    PENDING = "pending", "En attente"
    CONFIRMED = "confirmed", "Confirmé"
    OUT_FOR_DELIVERY = "out_for_delivery", "En livraison"
    DELIVERED = "delivered", "Livré et payé"
    CANCELLED = "cancelled", "Annulé"


class GuardedOrderManager(models.Manager):
    """Blocks accidental ``Order.objects.create()`` outside the service layer."""

    def create(self, **kwargs):  # type: ignore[override]
        raise RuntimeError(
            "Order.objects.create() is disabled. Persist new orders only via "
            "orders.services.create_order.create_order()."
        )


class Order(models.Model):
    """Legacy ``product`` / ``buyer`` rows may coexist with service-layer fields."""

    class ClientConfirmation(models.TextChoices):
        AWAITING = "awaiting", "En attente"
        CONFIRMED = "confirmed", "Confirmée par la cliente"
        DECLINED = "declined", "Annulée par la cliente"
        EXPIRED = "expired", "Délai dépassé"

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="orders",
        null=True,
        blank=True,
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
        null=True,
        blank=True,
    )
    flash_sale = models.ForeignKey(
        "flash_sales.FlashSale",
        on_delete=models.PROTECT,
        related_name="orders",
        null=True,
        blank=True,
    )
    customer_name = models.CharField(max_length=255, blank=True, null=True)
    customer_phone = models.CharField(max_length=32, blank=True, null=True)
    status = models.CharField(
        max_length=16,
        choices=OrderStatus.choices,
        default=OrderStatus.PENDING,
        db_index=True,
    )
    client_request_id = models.CharField(
        max_length=128,
        unique=True,
        db_index=True,
        null=True,
        blank=True,
    )
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=0,  # FCFA : unités entières, jamais de centimes
        default=Decimal("0"),
    )
    # Confirmation par la cliente (SPEC_06 F1) : axe independant de ``status``.
    # Vide = aucune demande (commande anterieure, ou fonction coupee).
    client_confirmation = models.CharField(
        max_length=10,
        choices=ClientConfirmation.choices,
        blank=True,
        default="",
        db_default="",
        verbose_name="Confirmation cliente",
    )
    client_confirmation_token = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False
    )
    client_confirmed_at = models.DateTimeField(
        null=True, blank=True, verbose_name="Confirmée par la cliente le"
    )
    client_confirmation_deadline = models.DateTimeField(
        null=True, blank=True, verbose_name="Échéance de confirmation"
    )
    payment_phone_snapshot = models.CharField(
        max_length=16,
        blank=True,
        default="",
        db_default="",
        verbose_name="Numéro de paiement figé",
        help_text="Numéro qui reçoit le paiement, tel qu'il était à la commande.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = GuardedOrderManager()
    service_objects = models.Manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["client_confirmation", "client_confirmation_deadline"],
                name="order_confirm_deadline_idx",
            )
        ]

    def __str__(self) -> str:
        if self.flash_sale_id:
            return f"Order {self.pk} — flash_sale={self.flash_sale_id}"
        return f"Order {self.pk} — legacy"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    product_name_snapshot = models.CharField(max_length=255)
    price_snapshot = models.DecimalField(max_digits=12, decimal_places=0)  # FCFA entiers
    # Prix conseille par le grossiste au moment de la vente ; vide pour un produit de la boutique.
    advised_price_snapshot = models.DecimalField(
        max_digits=12, decimal_places=0, null=True, blank=True,
        verbose_name="Prix conseillé au moment de la vente (FCFA)",
    )
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.product_name_snapshot} x{self.quantity}"


class UnhonoredOrder(models.Model):
    """Commande non honoree : livraison refusee ou cliente injoignable (F-59 / D2).

    Une ligne est creee quand le vendeur marque la livraison « Echec ». Le
    numero (8 derniers chiffres) cumule ces echecs sur une fenetre glissante :
    voir ``orders.services.unhonored``. Une commande ensuite annulee par le
    vendeur ne compte plus.
    """

    order = models.OneToOneField(
        Order, on_delete=models.CASCADE, related_name="unhonored_record"
    )
    phone_key = models.CharField(max_length=16, db_index=True)
    seller = models.ForeignKey(
        "accounts.SellerProfile",
        on_delete=models.CASCADE,
        related_name="unhonored_orders",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Commande non honorée"
        verbose_name_plural = "Commandes non honorées"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Non honorée #{self.order_id} ({self.phone_key})"


class PhoneUnblock(models.Model):
    """Deblocage d'un numero : par une vendeuse (sa boutique) ou l'admin (global).

    Les echecs anterieurs au deblocage ne comptent plus pour la boutique
    concernee (``seller``) ou, si ``seller`` est vide, pour toutes.
    """

    phone_key = models.CharField(max_length=16, db_index=True)
    seller = models.ForeignKey(
        "accounts.SellerProfile",
        on_delete=models.CASCADE,
        related_name="phone_unblocks",
        null=True,
        blank=True,
        help_text="Vide = deblocage global (administration).",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Déblocage de numéro"
        verbose_name_plural = "Déblocages de numéros"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        scope = f"boutique {self.seller_id}" if self.seller_id else "global"
        return f"Déblocage {self.phone_key} ({scope})"


class ClientConfirmationSettings(models.Model):
    """Reglage unique : delai laisse a la cliente pour confirmer (SPEC_06 D2)."""

    SINGLETON_PK = 1
    DEFAULT_DELAY_MINUTES = 120

    delay_minutes = models.PositiveIntegerField(
        default=DEFAULT_DELAY_MINUTES,
        validators=[MinValueValidator(5), MaxValueValidator(2880)],
        verbose_name="Délai de confirmation (minutes)",
        help_text="S'applique aux nouvelles commandes. De 5 minutes à 48 heures.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Réglage de la confirmation cliente"
        verbose_name_plural = "Réglage de la confirmation cliente"

    def __str__(self) -> str:
        return f"Délai de confirmation : {self.delay_minutes} min"

    def save(self, *args, **kwargs):
        self.pk = self.SINGLETON_PK
        kwargs.pop("force_insert", None)
        super().save(*args, **kwargs)
