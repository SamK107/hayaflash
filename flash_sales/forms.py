from __future__ import annotations

from datetime import timedelta

from django import forms
from django.utils import timezone

from .models import FlashSale
from .services.rules import (  # source unique des regles metier
    MAX_DURATION_MINUTES,
    SaleRuleError,
    check_daily_limit,
    check_no_overlap,
)

DURATION_CHOICES = [
    ("60", "1 heure"),
    ("120", "2 heures (maximum)"),
    ("custom", "Durée personnalisée (max 2h)"),
]


DESCRIPTION_MAX_LENGTH = 500

class FlashSaleForm(forms.ModelForm):
    # Champs virtuels — pas dans le modele
    duration_preset = forms.ChoiceField(
        choices=DURATION_CHOICES,
        label="Durée de la vente *",
        initial="60",
        widget=forms.Select(attrs={"class": "hf-input", "x-model": "durationPreset"}),
    )
    custom_duration_minutes = forms.IntegerField(
        required=False,
        min_value=15,
        max_value=MAX_DURATION_MINUTES,
        label="Durée personnalisée (minutes)",
        widget=forms.NumberInput(
            attrs={
                "class": "hf-input",
                "placeholder": "Ex: 90 pour 1h30 (max 120)",
                "min": 15,
                "max": MAX_DURATION_MINUTES,
                "x-show": "durationPreset === 'custom'",
                "x-cloak": "",
            }
        ),
    )

    class Meta:
        model = FlashSale
        fields = [
            "title",
            "description",
            "teasers",
            "start_time",
            "delivery_zone",
            "category",
            "cover_image",
            "max_orders",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "Ex: Vente Flash Sacs - Vendredi soir",
                    "class": "hf-input",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "rows": 3,
                    "maxlength": DESCRIPTION_MAX_LENGTH,
                    "placeholder": "Décrivez votre vente : produits, conditions, zone...",
                    "class": "hf-input",
                }
            ),
            "teasers": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "8 sacs de luxe\n15 montres dorées\n5 parfums\nBazin satin à prix cassé",
                    "class": "hf-input",
                    "style": "resize:vertical",
                }
            ),
            "start_time": forms.DateTimeInput(
                attrs={
                    "class": "hf-input",
                    "type": "datetime-local",
                }
            ),
            "delivery_zone": forms.TextInput(
                attrs={
                    "placeholder": "Ex: Bamako, ACI 2000",
                    "class": "hf-input",
                }
            ),
            "category": forms.Select(attrs={"class": "hf-input"}),
            "max_orders": forms.NumberInput(
                attrs={
                    "placeholder": "Laisser vide = illimité",
                    "min": 1,
                    "class": "hf-input",
                }
            ),
        }
        labels = {
            "title": "Titre de la vente *",
            "description": "Description",
            "start_time": "Date et heure de début *",
            "delivery_zone": "Zone de livraison",
            "cover_image": "Image de couverture",
            "max_orders": "Plafond de commandes",
            "teasers": "APERÇUS — Découvrez ce qui arrive bientôt",
        }

    def __init__(self, *args, seller=None, existing_sale_pk=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._seller = seller
        self._existing_sale_pk = existing_sale_pk
        self.fields["category"].choices = [("", "Type de produits de la boutique")] + list(
            self.fields["category"].choices
        )[1:]
        # Nouvelle vente : type de produits de la boutique par defaut.
        if not (kwargs.get("instance") and kwargs["instance"].pk) and seller is not None:
            self.initial.setdefault("category", getattr(seller, "category", ""))

        # Pre-remplir les champs virtuels si edition
        instance = kwargs.get("instance")
        if instance and instance.pk and instance.start_time and instance.end_time:
            delta_minutes = int(
                (instance.end_time - instance.start_time).total_seconds() / 60
            )
            preset_values = {60: "60", 120: "120"}
            if delta_minutes in preset_values:
                self.initial["duration_preset"] = preset_values[delta_minutes]
            else:
                self.initial["duration_preset"] = "custom"
                self.initial["custom_duration_minutes"] = delta_minutes

        # Forcer timezone-aware sur le widget datetime-local
        if instance and instance.start_time:
            local_start = timezone.localtime(instance.start_time)
            self.initial["start_time"] = local_start.strftime("%Y-%m-%dT%H:%M")

    def _compute_duration_minutes(self) -> int | None:
        preset = self.cleaned_data.get("duration_preset")
        if preset == "custom":
            return self.cleaned_data.get("custom_duration_minutes")
        try:
            return int(preset)
        except (TypeError, ValueError):
            return None

    def clean_start_time(self):
        start = self.cleaned_data.get("start_time")
        if start and start < timezone.now() - timedelta(minutes=5):
            raise forms.ValidationError(
                "La date de début ne peut pas être dans le passé."
            )
        return start

    def clean_description(self):
        """500 caracteres au plus ; une description deja plus longue et non modifiee reste acceptee."""
        value = (self.cleaned_data.get("description") or "").replace("\r\n", "\n")
        previous = (self.instance.description or "").replace("\r\n", "\n").strip()
        if len(value) > DESCRIPTION_MAX_LENGTH and value != previous:
            raise forms.ValidationError(
                f"Description trop longue : {len(value)} caractères, {DESCRIPTION_MAX_LENGTH} au maximum."
            )
        return value

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        preset = cleaned.get("duration_preset")

        if not start or not preset:
            return cleaned

        # Validation duree personnalisee obligatoire
        if preset == "custom":
            custom_min = cleaned.get("custom_duration_minutes")
            if not custom_min:
                self.add_error(
                    "custom_duration_minutes", "Precisez la duree en minutes."
                )
                return cleaned
            duration_minutes = custom_min
        else:
            duration_minutes = int(preset)

        # Plafond absolu
        if duration_minutes > MAX_DURATION_MINUTES:
            self.add_error(
                "duration_preset",
                f"La duree maximale autorisee est de 2 heures ({MAX_DURATION_MINUTES} min).",
            )
            return cleaned

        end_time = start + timedelta(minutes=duration_minutes)
        cleaned["end_time"] = end_time
        cleaned["duration_minutes"] = duration_minutes
        # Mettre à jour l'instance dès maintenant pour que _post_clean()
        # voie le bon end_time et n'échoue pas sur FlashSale.clean()
        self.instance.end_time = end_time

        # Regle des 3 ventes/jour : source unique dans services/rules.py
        if self._seller:
            try:
                check_daily_limit(
                    self._seller, start, exclude_pk=self._existing_sale_pk
                )
            except SaleRuleError as exc:
                self.add_error("start_time", " ".join(exc.messages))
            else:
                # Pas de chevauchement avec une autre vente du vendeur (F-90)
                try:
                    check_no_overlap(
                        self._seller, start, end_time, exclude_pk=self._existing_sale_pk
                    )
                except SaleRuleError as exc:
                    self.add_error("start_time", " ".join(exc.messages))

        return cleaned
