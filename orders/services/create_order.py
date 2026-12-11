from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F

from distrib.services.pricing import advised_prices
from flash_sales.models import FlashSale
from flash_sales.services.ordering import assert_flash_sale_accepts_orders
from orders.models import Order, OrderItem, OrderStatus
from orders.services.client_confirmation import prepare_new_order
from orders.services.dashboard import invalidate_seller_kpi_cache
from products.models import FlashSaleProduct, Product


logger = logging.getLogger(__name__)


def _advised_prices(product_ids) -> dict:
    """Prix conseilles a figer sur les lignes. Jamais bloquant : une commande
    n'echoue pas a cause de Distrib."""
    try:
        with transaction.atomic():
            return advised_prices(product_ids)
    except Exception:
        logger.exception("Prix conseillé non enregistré")
        return {}


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValidationError({field: "Doit être un texte non vide."})
    stripped = value.strip()
    if not stripped:
        raise ValidationError({field: "Doit être un texte non vide."})
    return stripped


def _validate_create_order_payload(data: dict[str, Any]) -> None:
    if not isinstance(data, dict):
        raise ValidationError("Les données doivent être un dictionnaire.")

    for key in (
        "flash_sale_id",
        "customer_name",
        "customer_phone",
        "client_request_id",
        "items",
        "delivery",
    ):
        if key not in data:
            raise ValidationError({key: "Ce champ est obligatoire."})

    if not isinstance(data["delivery"], dict):
        raise ValidationError({"delivery": "Doit être un objet JSON."})

    if not isinstance(data["flash_sale_id"], int) or data["flash_sale_id"] < 1:
        raise ValidationError({"flash_sale_id": "Doit être un entier positif."})

    _require_str(data["customer_name"], "customer_name")
    _require_str(data["customer_phone"], "customer_phone")
    _require_str(data["client_request_id"], "client_request_id")

    items = data["items"]
    if not isinstance(items, list) or not items:
        raise ValidationError({"items": "Doit être une liste non vide d'articles."})

    for i, row in enumerate(items):
        if not isinstance(row, dict):
            raise ValidationError({"items": f"La ligne {i} doit être un objet."})
        if "product_id" not in row or "quantity" not in row:
            raise ValidationError(
                {"items": f"La ligne {i} doit contenir product_id et quantity."}
            )
        pid = row["product_id"]
        qty = row["quantity"]
        if not isinstance(pid, int) or pid < 1:
            raise ValidationError({"items": f"Ligne {i} : product_id invalide."})
        if not isinstance(qty, int) or qty < 1:
            raise ValidationError({"items": f"Ligne {i} : la quantité doit être au moins 1."})


def _aggregate_quantities(items: Iterable[dict[str, Any]]) -> dict[int, int]:
    totals: dict[int, int] = defaultdict(int)
    for row in items:
        totals[int(row["product_id"])] += int(row["quantity"])
    return dict(totals)


def _create_order_transactional(data: dict[str, Any]) -> Order:
    """
    Runs under transaction.atomic() (see create_order).

    Concurrency: select_for_update() on the idempotency row, flash sale, and
    each product line; stock is decremented with stock_available__gte guard to avoid
    oversell when requests run in parallel.
    """
    flash_sale_id = int(data["flash_sale_id"])
    client_request_id = _require_str(data["client_request_id"], "client_request_id")

    existing = (
        Order.objects.select_for_update()
        .filter(client_request_id=client_request_id)
        .first()
    )
    if existing is not None:
        return existing

    items = data["items"]
    assert isinstance(items, list)
    totals_by_product = _aggregate_quantities(items)

    flash_sale = FlashSale.objects.select_for_update().get(pk=flash_sale_id)
    assert_flash_sale_accepts_orders(flash_sale)

    locked: dict[int, Product] = {}
    prices: dict[int, Decimal] = {}
    for product_id in sorted(totals_by_product):
        # Le produit doit etre rattache (et actif) sur CETTE vente via le
        # catalogue reutilisable (FlashSaleProduct) -- Product n'a plus de FK
        # directe vers FlashSale depuis le refactor catalogue/Publication
        # rapide.
        link = (
            FlashSaleProduct.objects.filter(
                flash_sale_id=flash_sale.id, product_id=product_id, is_active=True
            )
            .select_related("product")
            .first()
        )
        if link is None:
            raise ValidationError(
                {"items": f"Le produit {product_id} est introuvable dans cette vente flash."}
            )
        product = Product.objects.select_for_update().get(pk=product_id)
        need = totals_by_product[product_id]
        if product.stock_available < need:
            raise ValidationError(
                {
                    "items": (
                        f"Stock insuffisant pour le produit {product_id} "
                        f"(demandé : {need}, disponible : {product.stock_available})."
                    )
                }
            )
        locked[product_id] = product
        prices[product_id] = link.effective_price

    order = Order.service_objects.create(
        flash_sale=flash_sale,
        customer_name=_require_str(data["customer_name"], "customer_name"),
        customer_phone=_require_str(data["customer_phone"], "customer_phone"),
        status=OrderStatus.PENDING,
        client_request_id=client_request_id,
    )

    advised = _advised_prices(totals_by_product)
    for row in items:
        pid = int(row["product_id"])
        qty = int(row["quantity"])
        product = locked[pid]
        OrderItem.objects.create(
            order=order,
            product=product,
            product_name_snapshot=product.name,
            price_snapshot=Decimal(prices[pid]),
            advised_price_snapshot=advised.get(pid),
            quantity=qty,
        )

    for product_id, need in totals_by_product.items():
        updated = Product.objects.filter(
            pk=product_id,
            stock_available__gte=need,
        ).update(stock_available=F("stock_available") - need)
        if updated != 1:
            raise ValidationError(
                {
                    "items": (
                        f"Le stock du produit {product_id} a changé pendant votre commande. "
                        "Veuillez réessayer."
                    )
                }
            )

    _record_stock_movements(order=order, totals_by_product=totals_by_product)

    total_amount = _compute_order_total(order)
    order.total_amount = total_amount
    order.save(update_fields=["total_amount", "updated_at"])
    _create_delivery_for_order(order=order, delivery_data=data["delivery"])
    # SPEC_06 : numero de paiement fige et demande de confirmation. Ne leve jamais.
    prepare_new_order(order, totals_by_product)

    return order


def _record_stock_movements(*, order: Order, totals_by_product: dict[int, int]) -> None:
    """Cree les mouvements de stock RESERVATION pour chaque ligne."""
    from products.models import StockMovement

    movements = [
        StockMovement(
            product_id=product_id,
            order=order,
            quantity_change=-quantity,
            movement_type=StockMovement.MovementType.RESERVATION,
        )
        for product_id, quantity in totals_by_product.items()
    ]
    StockMovement.objects.bulk_create(movements)


def _compute_order_total(order: Order):
    from delivery.services.delivery import compute_order_total

    return compute_order_total(order)


def _create_delivery_for_order(*, order: Order, delivery_data: dict):
    from delivery.services.delivery import create_delivery_for_order

    return create_delivery_for_order(order=order, delivery_data=delivery_data)


def _invalidate_seller_kpi_for_order(order: Order) -> None:
    if not order.flash_sale_id:
        return
    fs = FlashSale.objects.select_related("owner__user").get(pk=order.flash_sale_id)
    invalidate_seller_kpi_cache(fs.owner.user)
    if fs.public_slug and fs.owner.public_slug:
        from analytics.services.cache import invalidate_for_order

        invalidate_for_order(
            flash_sale_id=fs.pk,
            seller_id=fs.owner_id,
            seller_slug=fs.owner.public_slug,
            flash_slug=fs.public_slug,
        )


def create_order(data: dict[str, Any]) -> Order:
    """
    Create an order and line items, or return an existing order for the same
    client_request_id (idempotent retries).
    """
    _validate_create_order_payload(data)
    try:
        with transaction.atomic():
            order = _create_order_transactional(data)
    except IntegrityError:
        try:
            order = Order.objects.get(client_request_id=data["client_request_id"])
        except Order.DoesNotExist:
            raise
    _invalidate_seller_kpi_for_order(order)
    # AuditLog (best-effort, hors transaction)
    try:
        from core.models import audit

        audit(
            "order.created",
            entity_type="Order",
            entity_id=order.pk,
            flash_sale_id=order.flash_sale_id,
            total=float(order.total_amount),
            customer_phone=order.customer_phone or "",
        )
    except Exception:
        pass
    # Notification async (hors transaction, best-effort)
    try:
        from notifications.tasks import send_order_confirmation

        send_order_confirmation.delay(order.pk)
    except Exception:
        pass  # Ne jamais bloquer une commande pour une notif
    return order
