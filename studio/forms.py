from django import forms

from .models import Background, Fmt, ShopBrandKit, StudioCreation


class ProcessForm(forms.Form):
    background = forms.ChoiceField(choices=Background.choices, initial=Background.WHITE)
    color = forms.RegexField(regex=r"^#[0-9A-Fa-f]{6}$", required=False, initial="#FFFFFF")
    shadow = forms.BooleanField(required=False)
    enhance = forms.BooleanField(required=False)
    cutout = forms.BooleanField(required=False)
    fmt = forms.ChoiceField(choices=Fmt.choices, initial=Fmt.SQUARE)


class BrandKitForm(forms.ModelForm):
    class Meta:
        model = ShopBrandKit
        fields = ("primary_color", "logo", "font", "default_background")

    def clean_primary_color(self):
        import re

        value = self.cleaned_data["primary_color"]
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise forms.ValidationError("Choisis une couleur valide.")
        return value.upper()


class PosterForm(forms.Form):
    template = forms.ChoiceField(choices=StudioCreation.Poster.choices)
    creations = forms.ModelMultipleChoiceField(queryset=StudioCreation.objects.none())
    name = forms.CharField(max_length=80, required=False)
    price = forms.IntegerField(min_value=0, max_value=100_000_000, required=False)
    old_price = forms.IntegerField(min_value=0, max_value=100_000_000, required=False)
    subtitle = forms.CharField(max_length=60, required=False)
    sale = forms.ModelChoiceField(queryset=None, required=False)

    def __init__(self, *args, shop=None, **kwargs):
        super().__init__(*args, **kwargs)
        from flash_sales.models import FlashSale

        self.fields["creations"].queryset = StudioCreation.objects.filter(
            shop=shop, kind=StudioCreation.Kind.PHOTO).exclude(review=StudioCreation.Review.IGNORED)
        self.fields["sale"].queryset = FlashSale.objects.filter(owner=shop)

    def clean(self):
        d = super().clean()
        t, ch = d.get("template"), d.get("creations")
        if not t or ch is None:
            return d
        if t == "grid" and len(ch) != 4:
            self.add_error("creations", "Choisis exactement 4 photos pour la planche.")
        elif t != "grid" and len(ch) != 1:
            self.add_error("creations", "Choisis une seule photo.")
        if t == "promo" and not (d.get("price") and d.get("old_price") and d["old_price"] > d["price"]):
            self.add_error("old_price", "L'ancien prix doit être plus grand que le prix promo.")
        if t in ("price", "promo") and not d.get("name"):
            self.add_error("name", "Écris le nom du produit.")
        if t == "flash" and not d.get("sale") and not d.get("subtitle"):
            self.add_error("sale", "Choisis une vente ou écris la date.")
        return d
