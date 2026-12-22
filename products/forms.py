from django import forms

from .models import Product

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

    def clean_description(self):
        """500 caracteres au plus ; une description deja plus longue et non modifiee reste acceptee."""
        value = (self.cleaned_data.get("description") or "").replace("\r\n", "\n")
        previous = (self.instance.description or "").replace("\r\n", "\n").strip()
        if len(value) > DESCRIPTION_MAX_LENGTH and value != previous:
            raise forms.ValidationError(
                f"Description trop longue : {len(value)} caractères, {DESCRIPTION_MAX_LENGTH} au maximum."
            )
        return value
