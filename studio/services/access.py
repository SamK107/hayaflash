"""Quelle boutique ? Vendeuse = la sienne ; staff = n'importe laquelle (selecteur). SPEC_09 §7."""

from __future__ import annotations

from django.http import Http404

from accounts.models import SellerProfile

SESSION_KEY = "studio_shop_id"


def resolve_shop(request) -> SellerProfile:
    user = request.user
    own = getattr(user, "seller_profile", None)
    if user.is_staff:
        raw = request.GET.get("shop") or request.POST.get("shop") or request.session.get(SESSION_KEY)
        if raw:
            try:
                shop = SellerProfile.objects.select_related("user").get(pk=int(raw))
            except (ValueError, SellerProfile.DoesNotExist):
                raise Http404 from None
            request.session[SESSION_KEY] = shop.pk
            return shop
        if own is not None:
            return own
        return None  # staff sans boutique choisie : la vue affiche le selecteur
    if own is None:
        raise Http404
    return own


def shop_label(shop: SellerProfile) -> str:
    return shop.business_name or shop.user.display_name or shop.seller_code
