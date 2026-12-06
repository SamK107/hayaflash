"""Routes publiques de la confirmation par la cliente (SPEC_06 F1). Montees a la racine."""

from __future__ import annotations

from django.urls import path

from orders import public_views

urlpatterns = [
    path("c/<str:token>/", public_views.confirmation_page, name="order_confirmation"),
    path("c/<str:token>/confirmer/", public_views.confirm, name="order_confirmation_confirm"),
    path("c/<str:token>/annuler/", public_views.decline, name="order_confirmation_decline"),
]
