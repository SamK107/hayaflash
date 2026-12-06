"""Comptage distinct des boutiques et inscriptions a prendre en charge (SPEC_06 F2.2). Lecture seule."""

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


def new_signups():
    """Vraies vendeuses inscrites seules et pas encore prises en charge (niveau de confiance 0).

    Exclut les boutiques maison, les boutiques affiliees ou invitees par un grossiste,
    les grossistes et l'equipe. Aucun envoi externe.
    """
    return (
        SellerProfile.objects.filter(
            is_house_shop=False,
            trust_level=SellerProfile.TrustLevel.UNVERIFIED,
            user__is_staff=False,
            user__distributor__isnull=True,
        )
        .exclude(pk__in=_affiliated_ids())
        .exclude(user__phone__in=ResellerInvite.objects.values("phone"))
        .select_related("user")
        .order_by("-created_at")
    )
