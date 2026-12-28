from __future__ import annotations

from datetime import time

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.choices import SaleCategory
from core.uploads import RandomUploadPath
from core.validators import AUDIO_VALIDATORS, IMAGE_VALIDATORS


class SaleOpeningRefused(ValueError):
    """L'ouverture est refusee par une regle metier (quota, 3/jour, duree).

    Sous-classe de ValueError : les vues qui attrapent deja ValueError affichent
    le message au vendeur.
    """


class FlashSaleStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Programmée"
    LIVE = "live", "En cours"
    CLOSED = "closed", "Fermée"
    EXECUTING = "executing", "En exécution"
    COMPLETED = "completed", "Terminée"
    CANCELLED = "cancelled", "Annulée"


class FlashSale(models.Model):
    title = models.CharField(max_length=255, verbose_name="Titre")
    description = models.TextField(blank=True, verbose_name="Description")
    cover_image = models.ImageField(
        upload_to=RandomUploadPath("flash_sales/covers"),
        validators=IMAGE_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Image de couverture",
    )
    public_slug = models.SlugField(
        max_length=80,
        unique=True,
        blank=True,
        db_index=True,
        help_text="Slug public pour la page de partage (/f/<slug>/).",
    )
    start_time = models.DateTimeField(verbose_name="Début")
    end_time = models.DateTimeField(verbose_name="Fin")
    status = models.CharField(
        max_length=16,
        choices=FlashSaleStatus.choices,
        default=FlashSaleStatus.SCHEDULED,
        db_index=True,
        verbose_name="Statut",
    )
    owner = models.ForeignKey(
        "accounts.SellerProfile",
        on_delete=models.PROTECT,
        related_name="flash_sales",
        verbose_name="Vendeur",
    )
    delivery_zone = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Zone de livraison",
        help_text="Ex: Bamako, ACI 2000, Kalaban Coura",
    )
    category = models.CharField(
        max_length=20,
        choices=SaleCategory.choices,
        blank=True,
        verbose_name="Type de produits",
        help_text="Vide = type de produits de la boutique.",
    )
    max_orders = models.IntegerField(
        null=True,
        blank=True,
        verbose_name="Plafond de commandes",
        help_text="Laisser vide pour illimité",
    )
    description_audio = models.FileField(
        upload_to=RandomUploadPath("audio/sales"),
        validators=AUDIO_VALIDATORS,
        null=True,
        blank=True,
        verbose_name="Description vocale",
        help_text="Enregistrement audio de la description (WebM/OGG)",
    )
    teasers = models.TextField(
        blank=True,
        default="",
        verbose_name="Teasers page d'attente",
        help_text="Un teaser par ligne. Ex: 8 sacs de luxe · 15 montres · 5 parfums",
    )
    # Lot B : la description suit les produits tant que le vendeur ne l'ecrit pas.
    # db_default : un retour arriere du code reste possible sans retour de migration.
    description_auto = models.BooleanField(default=False, db_default=False, editable=False)
    closed_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Fermée le",
        help_text="Heure de fermeture : le créneau est libre à partir de là. La fin prévue est conservée.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Catalogue reutilisable : un Product peut etre rattache a plusieurs
    # ventes via FlashSaleProduct (prix promo / ordre / actif par vente).
    # M2M via `through` -> conserve `sale.products.all()/.filter()/.prefetch_related()`
    # fonctionnels partout ou c'etait deja utilise (vues, API, pages publiques,
    # analytics) sans avoir a reecrire chaque appelant.
    products = models.ManyToManyField(
        "products.Product",
        through="products.FlashSaleProduct",
        through_fields=("flash_sale", "product"),
        related_name="+",
        blank=True,
    )

    class Meta:
        ordering = ["-start_time"]
        verbose_name = "Vente flash"
        verbose_name_plural = "Ventes flash"

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.end_time is not None and self.start_time is not None:
            if self.end_time <= self.start_time:
                raise ValidationError("La fin doit être après le début.")

    def save(self, *args, **kwargs):
        if not self.public_slug:
            from flash_sales.services.slugs import (
                generate_unique_flash_sale_public_slug,
            )

            self.public_slug = generate_unique_flash_sale_public_slug(self)

        from core.services.image_optimize import is_pending_upload, resize_uploaded_image

        if is_pending_upload(self.cover_image):
            resize_uploaded_image(self.cover_image)

        super().save(*args, **kwargs)

    @property
    def effective_category(self) -> str:
        """Categorie affichee : celle de la vente, sinon celle de la boutique."""
        return self.category or getattr(self.owner, "category", "") or SaleCategory.AUTRE

    @property
    def effective_category_label(self) -> str:
        return SaleCategory(self.effective_category).label

    def is_live(self):
        now = timezone.now()
        return self.start_time <= now <= self.end_time

    @property
    def seller_state(self) -> str:
        """Etat vendeur calcule par l'heure (voir services.ordering.seller_sale_state)."""
        from flash_sales.services.ordering import seller_sale_state

        return seller_sale_state(self)

    @property
    def is_scheduled(self):
        return self.status == FlashSaleStatus.SCHEDULED

    @property
    def accepts_orders(self):
        now = timezone.now()
        return (
            self.status == FlashSaleStatus.LIVE
            and self.start_time <= now <= self.end_time
        )

    def open_sale(self):
        non_reopenable = {
            FlashSaleStatus.CANCELLED,
            FlashSaleStatus.COMPLETED,
            FlashSaleStatus.CLOSED,
            FlashSaleStatus.EXECUTING,
            FlashSaleStatus.LIVE,
        }
        if self.status in non_reopenable:
            raise ValueError(
                f"Impossible d'ouvrir une vente avec le statut '{self.status}'."
            )
        update_fields = ["status", "updated_at"]
        now = timezone.now()
        # "Ouvrir la vente" promet au vendeur "Les commandes sont acceptees."
        # Mais accepts_orders()/is_live() se basent uniquement sur la fenetre
        # start_time..end_time, pas sur le statut : ouvrir une vente
        # programmee plus tot que prevu (cas normal, ex. le vendeur est prêt
        # en avance) laissait start_time dans le futur -> aucune commande
        # n'etait jamais acceptee malgre le message de succes (voir Phase
        # 10.0). On avance la fenetre a "maintenant" en conservant la duree
        # prevue par le vendeur.
        new_start, new_end = self.start_time, self.end_time
        if now < self.start_time:
            new_start = now
            new_end = now + (self.end_time - self.start_time)
            update_fields.extend(["start_time", "end_time"])
        # Defense en profondeur (F-29) : quota mensuel, 3 ventes/jour et duree
        # sont revérifies au passage a LIVE, pour l'ouverture manuelle comme
        # pour l'auto-open Celery. Refus : la vente garde son statut (rien n'est
        # modifie ni sauvegarde).
        from flash_sales.services.market_windows import check_market_window
        from flash_sales.services.rules import SaleRuleError, enforce_opening_rules

        try:
            # Ouverture en avance : les horaires changent, les plages s'appliquent.
            if new_start != self.start_time:
                check_market_window(new_start, new_end)
            enforce_opening_rules(self, new_start, new_end)
        except SaleRuleError as exc:
            raise SaleOpeningRefused(" ".join(exc.messages)) from exc
        self.start_time, self.end_time = new_start, new_end
        self.status = FlashSaleStatus.LIVE
        self.save(update_fields=update_fields)

    def close_sale(self):
        self.status = FlashSaleStatus.CLOSED
        self.closed_at = timezone.now()
        self.save(update_fields=["status", "closed_at", "updated_at"])

    def complete_sale(self):
        self.status = FlashSaleStatus.COMPLETED
        self.save(update_fields=["status", "updated_at"])

    def cancel_sale(self):
        # Une vente SCHEDULED dans sa fenetre horaire prend deja des commandes
        # (beat en retard, cf. ORDERABLE_STATUSES) : l'annuler ferait disparaitre
        # des commandes en cours du dashboard public. Meme regle que LIVE.
        # F-91 : seule une vente programmee, pas encore commandable et sans
        # aucune commande peut etre annulee (sinon le quota gratuit serait
        # contournable par POST direct et des commandes resteraient rattachees
        # a une vente « annulee »).
        from flash_sales.services.ordering import is_orderable_now

        if self.status == FlashSaleStatus.CANCELLED:
            raise ValueError("Cette vente est déjà annulée.")
        if self.status in (
            FlashSaleStatus.CLOSED,
            FlashSaleStatus.EXECUTING,
            FlashSaleStatus.COMPLETED,
        ):
            raise ValueError(
                "Impossible d'annuler une vente terminée ou clôturée."
            )
        if self.status == FlashSaleStatus.LIVE or is_orderable_now(self):
            raise ValueError(
                "Impossible d'annuler une vente en cours. Fermez-la d'abord."
            )
        if self.orders.exists():
            raise ValueError(
                "Impossible d'annuler une vente qui a déjà reçu des commandes."
            )
        self.status = FlashSaleStatus.CANCELLED
        self.save(update_fields=["status", "updated_at"])


def _day_field(label):
    # db_default : un retour arriere du code reste possible sans retour de migration.
    return models.BooleanField(default=True, db_default=True, verbose_name=label)


class MarketWindow(models.Model):
    """Plage d'ouverture du marche, reglable dans l'admin (spec lot B § 6.1).

    Lue uniquement par flash_sales/services/market_windows.py.
    """

    start_time = models.TimeField(verbose_name="Ouverture")
    end_time = models.TimeField(
        verbose_name="Fermeture", help_text="00:00 = minuit, à la fin de la journée."
    )
    # Spec lot B § 7.8 : heure des boutons « Quand ? » et jours ou la plage vaut.
    proposed_time = models.TimeField(
        null=True, blank=True, verbose_name="Heure proposée", help_text="Vide = heure d'ouverture."
    )
    monday = _day_field("Lun")
    tuesday = _day_field("Mar")
    wednesday = _day_field("Mer")
    thursday = _day_field("Jeu")
    friday = _day_field("Ven")
    saturday = _day_field("Sam")
    sunday = _day_field("Dim")
    is_active = models.BooleanField(default=True, verbose_name="Active")

    # Dans l'ordre de date.weekday().
    DAY_FIELDS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

    class Meta:
        ordering = ["start_time"]
        verbose_name = "Plage d'ouverture du marché"
        verbose_name_plural = "Plages d'ouverture du marché"

    def __str__(self):
        return f"{self.start_time:%H:%M} - {self.end_time:%H:%M}"

    def clean(self):
        super().clean()
        if self.start_time is None or self.end_time is None:
            return
        if self.end_time != time(0, 0) and self.end_time <= self.start_time:
            raise ValidationError("La fermeture doit être après l'ouverture (00:00 = minuit).")
        proposed = self.proposed_time
        if proposed is not None and not (
            self.start_time <= proposed and (self.end_time == time(0, 0) or proposed < self.end_time)
        ):
            raise ValidationError("L'heure proposée doit être dans la plage.")
        offered = proposed or self.start_time  # vide = ouverture
        closes = 24 * 60 if self.end_time == time(0, 0) else self.end_time.hour * 60 + self.end_time.minute
        if closes - (offered.hour * 60 + offered.minute) < 15:
            raise ValidationError("L'heure proposée doit être au moins 15 minutes avant la fermeture.")
        if self.is_active and not any(getattr(self, day) for day in self.DAY_FIELDS):
            raise ValidationError("Coche au moins un jour, ou décoche « Active ».")


class MarketSettings(models.Model):
    """Reglage unique du marche (spec lot B § 7.8).

    Lu uniquement par flash_sales/services/market_windows.py.
    """

    free_market = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Marché libre 24 h/24",
        help_text="Cochée, aucune plage n'est imposée aux ventes.",
    )

    class Meta:
        verbose_name = "Réglage du marché"
        verbose_name_plural = "Réglages du marché"

    def __str__(self):
        return "Marché"


class SaleInterest(models.Model):
    """
    Réservation d'intérêt d'un client pour la prochaine vente flash d'un vendeur.
    Créée depuis la page publique /f/<slug>/ quand la vente est terminée.
    """

    flash_sale = models.ForeignKey(
        FlashSale,
        on_delete=models.CASCADE,
        related_name="interests",
        verbose_name="Vente flash",
    )
    phone = models.CharField(max_length=32, verbose_name="Téléphone")
    name = models.CharField(max_length=150, blank=True, verbose_name="Nom")
    created_at = models.DateTimeField(auto_now_add=True)
    reminded_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Rappel envoyé le",
        help_text="Rempli automatiquement quand le rappel SMS a été envoyé.",
    )
    contacted_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Prévenu le",
        help_text="Rempli quand le vendeur marque l'inscrit comme prévenu (WhatsApp).",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Réservation d'intérêt"
        verbose_name_plural = "Réservations d'intérêt"
        indexes = [
            models.Index(fields=["flash_sale", "created_at"]),
        ]

    def __str__(self):
        return f"{self.phone} → {self.flash_sale}"


class HeadlineCondition(models.TextChoices):
    ALWAYS = "always", "Toujours"
    TONIGHT = "tonight", "Soir"
    MORNING = "morning", "Matin"
    WEEKEND = "weekend", "Week-end"
    STRUCK_PRICE = "struck_price", "Prix barré"
    MANUAL = "manual", "Au choix seulement"
    FRIDAY = "friday", "Vendredi"
    DATES = "dates", "Entre deux dates"


HEADLINE_MAX_LENGTH = 32


def _type_field(label):
    return models.BooleanField(default=False, verbose_name=label)


class SaleHeadline(models.Model):
    """Accroche proposee comme titre de vente, reglable dans l'admin (spec lot F).

    Lue uniquement par flash_sales/services/headlines.py.
    """

    text = models.CharField(max_length=HEADLINE_MAX_LENGTH, unique=True, verbose_name="Accroche")
    condition = models.CharField(
        max_length=20,
        choices=HeadlineCondition.choices,
        default=HeadlineCondition.ALWAYS,
        verbose_name="Condition",
    )
    for_women = models.BooleanField(default=False, verbose_name="S'adresse à une femme")
    # Types de produits autorises ; aucun coche = tous.
    for_mode = _type_field("Mode")
    for_chaussures = _type_field("Chaussures")
    for_beaute = _type_field("Beauté")
    for_electronique = _type_field("Électronique")
    for_alimentation = _type_field("Alimentation")
    for_maison = _type_field("Maison")
    for_autre = _type_field("Autre")
    # Condition « Entre deux dates » (fetes) : sans les deux, jamais proposee.
    date_from = models.DateField(null=True, blank=True, verbose_name="Du")
    date_to = models.DateField(null=True, blank=True, verbose_name="Au")
    position = models.PositiveIntegerField(default=0, verbose_name="Ordre")
    is_active = models.BooleanField(default=True, verbose_name="Active")

    TYPE_FIELDS = tuple(f"for_{value}" for value in SaleCategory.values)

    class Meta:
        ordering = ["position", "pk"]
        verbose_name = "Accroche"
        verbose_name_plural = "Accroches"

    def __str__(self):
        return self.text

    def _normalize_text(self) -> None:
        # Une seule espace entre les mots : le titre publie est normalise de meme.
        self.text = " ".join((self.text or "").split())

    def clean_fields(self, exclude=None):
        self._normalize_text()
        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValidationError("La date « Du » doit précéder la date « Au ».")

    def save(self, *args, **kwargs):
        self._normalize_text()
        super().save(*args, **kwargs)

    @property
    def categories(self) -> list[str]:
        return [value for value in SaleCategory.values if getattr(self, f"for_{value}")]
