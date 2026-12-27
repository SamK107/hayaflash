"""Formulaire de la creation sans rien rediger (spec lot B § 3.1).

Herite de FlashSaleForm : « Quand ? » est traduit en `start_time`, puis les
controles habituels s'appliquent (3 ventes par jour, chevauchement, 2 h). Le
quota et les regles sont revérifies par les services a l'enregistrement.
"""

from __future__ import annotations

from datetime import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.utils import timezone

from .forms import FlashSaleForm
from .services.assisted import (
    DEFAULT_DURATION_MINUTES,
    SLOT_VALUE_FORMAT,
    default_zone,
    shortened_minutes,
    upcoming_slots,
)
from .services.headlines import (
    HeadlineContext,
    all_headlines,
    headline_choices,
    headlines_enabled,
    last_used,
    product_facts,
    shop_titles,
)
from .services.market_windows import check_market_window
from .services.phrases import (
    is_today,
    moment_for,
    proposal_index,
    sale_day,
    title_proposals,
)
from .services.rules import SaleRuleError

OTHER_SLOT = "autre"
TITLE_MAX_LENGTH = 32
MISSING_WHEN_MESSAGE = "Choisis quand vendre."
PAST_SLOT_MESSAGE = "Cette heure est passée. Choisis une autre heure."
DEFAULT_PRESET = str(DEFAULT_DURATION_MINUTES)


def _parse_slot(value: str) -> datetime | None:
    try:
        return timezone.make_aware(datetime.strptime(value, SLOT_VALUE_FORMAT))
    except ValueError:
        return None


class AssistedSaleForm(FlashSaleForm):
    when = forms.CharField(required=False, label="Quand ?")

    def __init__(self, *args, seller, source_sale=None, **kwargs):
        super().__init__(*args, seller=seller, **kwargs)
        self.source_sale = source_sale
        self.now = timezone.now()
        self.slots = upcoming_slots(self.now)
        # Accroches (lot F) : lues une fois pour tout le formulaire.
        self.headlines = headlines_enabled()
        if self.headlines:
            self.headline_list = all_headlines()
            self.last_headline = last_used(self.headline_list, shop_titles(seller))
            self.sale_facts = product_facts(source_sale) if source_sale else {}
        for name in ("title", "start_time", "duration_preset"):
            self.fields[name].required = False
        # A 360 px : l'exemple des apercus tient en entier, le libelle vide aussi.
        self.fields["teasers"].widget.attrs["rows"] = 6
        self.fields["category"].choices = [("", "Comme ma boutique")] + list(
            self.fields["category"].choices
        )[1:]

        if source_sale is None:
            self.initial["delivery_zone"] = default_zone(seller)
        else:
            self._prefill(source_sale)
        if not self.initial.get("title"):
            self.initial["title"] = self.proposals_for(OTHER_SLOT)[0]

        if self.is_bound:
            data = self.data.copy()
            if data.get("when") != OTHER_SLOT:
                data["start_time"] = ""  # le bouton choisi fait foi
            if not data.get("duration_preset"):
                data["duration_preset"] = DEFAULT_PRESET
            if data["duration_preset"] != "custom":
                data["custom_duration_minutes"] = ""  # champ masque : ignore
            self.data = data
        # Masque et invalide, le champ bloquerait l'envoi : desactive hors « custom ».
        self.fields["custom_duration_minutes"].widget.attrs["x-bind:disabled"] = (
            "durationPreset !== 'custom'"
        )

    def _prefill(self, sale) -> None:
        """« Refaire ma derniere vente » : tout sauf la date et le titre, recree
        pour la nouvelle date (spec § 7.3)."""
        manual = "" if sale.description_auto else sale.description
        # Une description manuelle plus longue que la limite reste acceptee.
        self.instance.description = manual
        minutes = int((sale.end_time - sale.start_time).total_seconds() // 60)
        preset = str(minutes) if minutes in (60, 120) else "custom"
        self.initial.update(
            description=manual,
            delivery_zone=sale.delivery_zone,
            category=sale.category,
            max_orders=sale.max_orders,
            teasers=sale.teasers,
            duration_preset=preset,
        )
        if preset == "custom":
            self.initial["custom_duration_minutes"] = minutes

    # -- titres -------------------------------------------------------------

    def chosen_category(self) -> str:
        if self.is_bound:
            chosen = self.data.get("category")
        else:
            chosen = self.initial.get("category")
        return chosen or self._seller.category

    def proposals_for(
        self, when: str, start: datetime | None = None, *, category: str | None = None
    ) -> list[str]:
        """Les titres d'un choix « Quand ? », celui propose d'office en premier :
        les accroches (lot F), sinon les trois titres du lot B."""
        category = self.chosen_category() if category is None else category
        start = start or (None if when == OTHER_SLOT else _parse_slot(when))
        if self.headlines:
            context = HeadlineContext(
                category=category or "", start=start, **self.sale_facts
            )
            texts = headline_choices(self.headline_list, context, last=self.last_headline)
            if texts:
                return texts
        if when == OTHER_SLOT or start is None:
            return title_proposals(category, "autre", timezone.localdate(self.now))
        return title_proposals(
            category, moment_for(start), sale_day(start), today=is_today(start, self.now)
        )

    def current_title(self, title: str, when: str, start: datetime | None = None) -> str:
        """Un titre propose pour un autre moment ou un autre type est remplace
        par la proposition de meme rang ; un titre saisi ne change pas."""
        proposals = self.proposals_for(when, start)
        if title in proposals:
            return title
        if self.headlines:
            if self.is_bound and self.data.get("title_typed"):
                return title  # ecrit par la vendeuse : jamais remplace
            if any(h.text == title for h in self.headline_list):
                return proposals[0]
        index = proposal_index(title)
        return title if index is None else proposals[min(index, len(proposals) - 1)]

    # -- validation ---------------------------------------------------------

    def clean_start_time(self):
        """« Autre heure » : une heure passee est refusee avec le meme texte."""
        start = self.cleaned_data.get("start_time")
        if start and start <= self.now:
            raise ValidationError(PAST_SLOT_MESSAGE)
        return super().clean_start_time()

    def _resolve_when(self) -> None:
        cleaned = self.cleaned_data
        when = cleaned.get("when", "")
        if when == OTHER_SLOT:
            if not cleaned.get("start_time") and "start_time" not in self.errors:
                self.add_error("start_time", self.fields["start_time"].error_messages["required"])
            return
        start = _parse_slot(when)
        if start is None:
            self.add_error("when", MISSING_WHEN_MESSAGE)
        elif start <= self.now:
            self.add_error("when", PAST_SLOT_MESSAGE)
        else:
            cleaned["start_time"] = start

    def clean(self):
        self._resolve_when()
        cleaned = self.cleaned_data
        start = cleaned.get("start_time")
        if start and cleaned.get("duration_preset") == DEFAULT_PRESET:
            minutes = shortened_minutes(start)
            if minutes:
                cleaned["duration_preset"] = "custom"
                cleaned["custom_duration_minutes"] = minutes

        cleaned = super().clean()

        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        if start and end:
            try:
                check_market_window(start, end)
            except SaleRuleError as exc:
                self.add_error("start_time", " ".join(exc.messages))
        self._clean_assisted_title(start)
        return cleaned

    def _clean_assisted_title(self, start) -> None:
        if "title" in self.errors:
            return
        title = (self.cleaned_data.get("title") or "").strip()
        typed = self.headlines and bool(title and self.data.get("title_typed"))
        self.cleaned_data["title_typed"] = typed
        if self.headlines:
            title = " ".join(title.split())  # champ sur deux lignes : une seule en base
        when = self.cleaned_data.get("when") or self.data.get("when", "")
        proposals = self.proposals_for(when, start)
        current = self.current_title(title, when, start)
        if not title:
            title = proposals[0]
        elif current != title:
            title = current
        else:
            try:
                MaxLengthValidator(TITLE_MAX_LENGTH)(title)
            except ValidationError as exc:
                self.add_error("title", exc)
                return
        self.cleaned_data["title"] = title
