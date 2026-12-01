from __future__ import annotations

from django.db import models


class SaleSource(models.TextChoices):
    """F12 : source declaree dans le lien (parametre ``s``). Absente = direct."""

    DIRECT = "direct", "Direct"
    WHATSAPP = "wa", "WhatsApp"
    QR = "qr", "QR code"
    MARKET = "marche", "Marché"


class OrderSource(models.Model):
    """Source d'une commande publique. Aucune donnee personnelle (SPEC_05 § 8)."""

    order = models.OneToOneField(
        "orders.Order", on_delete=models.CASCADE, related_name="sale_source", verbose_name="Commande"
    )
    source = models.CharField(max_length=10, choices=SaleSource.choices, verbose_name="Source")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Source de commande"
        verbose_name_plural = "Sources de commandes"

    def __str__(self) -> str:
        return f"Commande {self.order_id} : {self.source}"
