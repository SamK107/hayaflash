"""Fabriques des tests SPEC_06 : vente en cours, commande passee par le service."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from distrib.models import ImportedProduct, ResellerInvite
from distrib.tests_catalog import make_wholesale
from distrib.tests_models import make_distributor, make_seller
from flash_sales.models import FlashSale, FlashSaleStatus
from orders.models import Order
from orders.services.create_order import create_order
from products.models import FlashSaleProduct, Product

CLIENT_NAME = "Fatoumata Diallo"
CLIENT_PHONE = "+22366554433"
CLIENT_ADDRESS = "Hamdallaye ACI, rue 312, porte 18"


def make_sale(seller, *, name="Sac wax", price=15000, stock=5):
    now = timezone.now()
    sale = FlashSale.objects.create(
        title="Drop du soir",
        start_time=now - timedelta(minutes=30),
        end_time=now + timedelta(hours=1),
        status=FlashSaleStatus.LIVE,
        owner=seller,
    )
    product = Product.objects.create(
        owner=seller, name=name, price=price, stock_available=stock, stock_initial=stock
    )
    FlashSaleProduct.objects.create(flash_sale=sale, product=product)
    return sale, product


def order_payload(sale, *products, quantity=1, phone=CLIENT_PHONE):
    return {
        "flash_sale_id": sale.pk,
        "customer_name": CLIENT_NAME,
        "customer_phone": phone,
        "client_request_id": str(uuid4()),
        "items": [{"product_id": p.pk, "quantity": quantity} for p in products],
        "delivery": {"address_text": CLIENT_ADDRESS, "geo_method": "manual"},
    }


def place_order(sale, *products, **kwargs) -> Order:
    order = create_order(order_payload(sale, *products, **kwargs))
    return Order.service_objects.get(pk=order.pk)


def make_distrib_product(*, om="+22376000009", reseller_phone="+22370000002", stock=5):
    """Boutique affiliee, produit importe d'un grossiste, vente en cours."""
    distributor = make_distributor(orange_money_number=om)
    seller = make_seller(reseller_phone, "Mariam")
    sale, product = make_sale(seller, name="Robe wax", price=4500, stock=stock)
    invite = ResellerInvite.objects.create(
        distributor=distributor,
        display_name="Mariam",
        phone=reseller_phone,
        status=ResellerInvite.Status.ACCEPTED,
        seller=seller,
    )
    ImportedProduct.objects.create(
        wholesale_product=make_wholesale(distributor),
        invite=invite,
        product=product,
        allocated_qty=stock,
    )
    return distributor, seller, sale, product
