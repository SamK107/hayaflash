"""Alertes de prix d'un produit importé d'un grossiste (F-195).

Jamais de blocage : le vendeur peut toujours vendre au prix voulu, à condition de
confirmer le niveau d'alerte exact (une confirmation « sous le prix conseillé » ne
vaut pas pour une vente à perte). Même règle pour le prix normal et le prix promo.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError

BELOW_ADVISED = "below_advised"
LOSS = "loss"


def price_alert(wholesale_product, price) -> dict | None:
    price = int(Decimal(price))
    wholesale = int(wholesale_product.wholesale_price)
    advised = int(wholesale_product.min_retail_price)
    name = wholesale_product.name
    if price < wholesale:
        return {
            "level": LOSS,
            "message": (
                f"Vente à perte : « {name} » à {price} FCFA, sous le prix d'achat au grossiste "
                f"({wholesale} FCFA). Perte de {wholesale - price} FCFA par article."
            ),
        }
    if price < advised:
        return {
            "level": BELOW_ADVISED,
            "message": (
                f"« {name} » à {price} FCFA : sous le prix conseillé par le grossiste ({advised} FCFA)."
            ),
        }
    return None


def product_price_alert(product, price) -> dict | None:
    """Alerte pour un produit d'une boutique ; rien pour un produit qui ne vient pas d'un grossiste."""
    if not getattr(settings, "DISTRIB_ENABLED", False) or price is None:
        return None
    imported = getattr(product, "distrib_import", None)
    if imported is None:
        return None
    return price_alert(imported.wholesale_product, price)


def advised_prices(product_ids) -> dict:
    """{product_id: prix conseille} pour les produits importes d'un grossiste."""
    if not getattr(settings, "DISTRIB_ENABLED", False):
        return {}
    from distrib.models import ImportedProduct

    return dict(
        ImportedProduct.objects.filter(product_id__in=list(product_ids)).values_list(
            "product_id", "wholesale_product__min_retail_price"
        )
    )


class PriceNeedsConfirmation(ValidationError):
    def __init__(self, alert: dict):
        self.alert = alert
        super().__init__(alert["message"])
