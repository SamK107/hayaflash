from django import forms
from django.core.exceptions import ValidationError

from .models import Product
from .services.naming import compose_product

DESCRIPTION_MAX_LENGTH = 500


class ProductForm(forms.ModelForm):
    image = forms.ImageField(required=False, label="Photo principale")

    class Meta:
        model = Product
        fields = [
            "name",
            "description",
            "price",
            "stock_initial",
            "unit",
            "display_order",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "placeholder": "Ex: Sac a main cuir rouge",
                    "class": "hf-input",
                }
            ),
            "description": forms.Textarea(
                attrs={"rows": 3, "maxlength": DESCRIPTION_MAX_LENGTH, "class": "hf-input"}
            ),
            "price": forms.NumberInput(
                attrs={"placeholder": "5000", "min": 0, "step": 1, "class": "hf-input"}
            ),
            "stock_initial": forms.NumberInput(
                attrs={"placeholder": "10", "min": 0, "class": "hf-input"}
            ),
            "unit": forms.TextInput(
                attrs={"placeholder": "piece", "class": "hf-input"}
            ),
            "display_order": forms.NumberInput(attrs={"min": 0, "class": "hf-input"}),
        }
        labels = {
            "name": "Nom du produit *",
            "description": "Description",
            "price": "Prix (FCFA) *",
            "stock_initial": "Quantité disponible *",
            "unit": "Unité",
            "display_order": "Ordre d'affichage",
        }

    def __init__(self, *args, simple_for=None, **kwargs):
        """``simple_for=boutique`` : ecran simple « Nouveau produit »
        (lot E). Nom, unite et ordre deviennent facultatifs, quantite 1."""
        super().__init__(*args, **kwargs)
        self.simple_for = simple_for
        if simple_for:
            for name in ("name", "unit", "display_order"):
                self.fields[name].required = False
            # « price » : sans cela le champ affiche le 0 par defaut du modele.
            self.initial.update(stock_initial=1, unit="piece", display_order=0, price=None)
            self.fields["price"].widget.attrs.update(inputmode="numeric", placeholder="")
            self.fields["stock_initial"].widget.attrs.update(inputmode="numeric", placeholder="")
            self.fields["name"].widget.attrs["placeholder"] = ""

    def choices_data(self) -> dict:
        """Les choix touches a l'ecran (champs hors formulaire Django)."""
        get = self.data.get
        return {
            "family": get("family", ""),
            "type": get("article_type", ""),
            "for_whom": get("for_whom", ""),
            "colors": self.data.getlist("colors") if self.data else [],
            "sizes": self.data.getlist("sizes") if self.data else [],
            "state": get("state", ""),
            "brand": get("brand", ""),
        }

    def clean_unit(self):
        return self.cleaned_data.get("unit") or "piece"

    def clean_display_order(self):
        return self.cleaned_data.get("display_order") or 0

    def clean(self):
        cleaned = super().clean()
        if self.simple_for:
            try:
                cleaned.update(
                    compose_product(
                        seller=self.simple_for,
                        choices=self.choices_data(),
                        name=cleaned.get("name", ""),
                        description=cleaned.get("description", ""),
                    )
                )
            except ValidationError as exc:
                self.add_error(None, exc)
        return cleaned

    def clean_description(self):
        """500 caracteres au plus ; une description deja plus longue et non modifiee reste acceptee."""
        value = (self.cleaned_data.get("description") or "").replace("\r\n", "\n")
        previous = (self.instance.description or "").replace("\r\n", "\n").strip()
        if len(value) > DESCRIPTION_MAX_LENGTH and value != previous:
            raise forms.ValidationError(
                f"Description trop longue : {len(value)} caractères, {DESCRIPTION_MAX_LENGTH} au maximum."
            )
        return value
