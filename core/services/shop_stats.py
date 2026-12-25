"""Comptage distinct des boutiques (SPEC_06 F2.2). Lecture seule.

L'alerte d'inscription est celle de `accounts/services/signup.py` (branche alertes) : une seule
implementation.
"""

from __future__ import annotations

from accounts.models import SellerProfile
from distrib.models import Distributor, ResellerInvite


def _affiliated_ids():
    return ResellerInvite.objects.filter(
        status=ResellerInvite.Status.ACCEPTED, seller__isnull=False
    ).values("seller_id")


def shop_breakdown() -> dict[str, int]:
    """Vendeuses directes, boutiques affiliees a un grossiste, boutiques maison, grossistes."""
    others = SellerProfile.objects.filter(is_house_shop=False)
    return {
        "direct": others.exclude(pk__in=_affiliated_ids())
        .filter(user__distributor__isnull=True)
        .count(),
        "affiliated": others.filter(pk__in=_affiliated_ids()).count(),
        "house": SellerProfile.objects.filter(is_house_shop=True).count(),
        "distributors": Distributor.objects.count(),
    }
