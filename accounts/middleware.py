"""Boutique suspendue : lecture seule.

Ferme par defaut : pour une boutique suspendue (SellerProfile.is_active faux),
toute methode d'ecriture est refusee avant la vue, sauf les exemptions
ci-dessous (docs/specs/B_SPEC.md § 4.2). Une nouvelle vue d'ecriture vendeuse
est donc bloquee sans rien ajouter ; une nouvelle action cliente, de compte ou
de donnees personnelles doit etre ajoutee a la liste.
"""

from __future__ import annotations

from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import render

from accounts.access import get_seller_or_none

SUSPENDED_WRITE_MESSAGE = (
    "Boutique suspendue : consultation seule. Aucune modification n'est possible. "
    "Contactez l'équipe HayaFlash : contact@hayaflash.com"
)

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

WRITE_ALLOWED_VIEWS = frozenset(
    {
        # Compte : connexion, deconnexion, mot de passe (seller_settings ne traite que lui).
        "login",
        "logout",
        "seller_settings",
        # Actions en tant que cliente, chez n'importe quelle boutique.
        "api-v1-orders",
        "flash_sale_interest",
        "shop_report",
        "order_confirmation_confirm",
        "order_confirmation_decline",
        "payments-initiate",
        # Webhooks Orange.
        "billing_callback_orange",
        "subscriptions:payment_callback",
        # Acceptation d'un document du programme partenaires : rôle partenaire, par jeton.
        "partner_doc_accept",
    }
)
# Espace Distrib (grossiste et revendeuse) : exempté pour tout ce qui n'écrit pas dans la
# boutique, y compris la réponse d'une revendeuse à un versement (décision du 01/12/2026).
WRITE_ALLOWED_NAMESPACES = frozenset({"distrib"})
# Exception à l'exemption de /distrib/ : l'IMPORT d'un produit du grossiste crée un produit
# dans la boutique de la revendeuse, donc reste refusé tant qu'elle est suspendue.
# Ces vues sont refusées même si leur espace de noms est exempté.
WRITE_BLOCKED_VIEWS = frozenset({"distrib:reseller_import"})


class SuspendedShopReadOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request) -> HttpResponse:
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.method in SAFE_METHODS:
            return None
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or user.is_staff:
            return None
        match = request.resolver_match
        blocked = match.view_name in WRITE_BLOCKED_VIEWS
        exempt = match.view_name in WRITE_ALLOWED_VIEWS or match.namespace in WRITE_ALLOWED_NAMESPACES
        if exempt and not blocked:
            return None
        seller = get_seller_or_none(user)
        if seller is None or seller.is_active:
            return None
        return _refusal(request)


def _refusal(request) -> HttpResponse:
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": SUSPENDED_WRITE_MESSAGE}, status=403)
    if request.headers.get("HX-Request"):
        return HttpResponseForbidden(SUSPENDED_WRITE_MESSAGE, content_type="text/plain; charset=utf-8")
    return render(
        request,
        "seller/shop_suspended.html",
        {"message": SUSPENDED_WRITE_MESSAGE},
        status=403,
    )
