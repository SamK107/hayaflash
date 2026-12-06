from django import forms

from .models import Background, Fmt, ShopBrandKit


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
