from __future__ import annotations

import json
import logging

from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.utils.encoders import JSONEncoder

from core.throttling import OrderSubmitRateThrottle
from delivery.services.delivery import delivery_public_snapshot
from orders.models import Order
from orders.services.client_order import OrderRateLimited, submit_public_order_api
from analytics.services.public_pages import build_referral_loop_context

logger = logging.getLogger(__name__)


def _validation_response(exc: ValidationError) -> tuple[dict, int]:
    detail = getattr(exc, "message_dict", None)
    if not detail:
        msgs = list(getattr(exc, "messages", [str(exc)]))
        detail = {"detail": msgs}
    if isinstance(exc, OrderRateLimited):
        return detail, status.HTTP_429_TOO_MANY_REQUESTS
    return detail, status.HTTP_400_BAD_REQUEST


def _referral_block(request, *, order: Order, product_id: int | None) -> dict:
    """Bloc « après commande ». La commande est déjà enregistrée : son échec, y compris
    une valeur non convertible en JSON, est journalisé et ne change pas la réponse."""
    if not order.flash_sale_id or not product_id:
        return {"available": False}
    try:
        referral = build_referral_loop_context(
            request,
            flash_sale_id=order.flash_sale_id,
            product_id=product_id,
            order_id=order.pk,
        )
        json.dumps(referral, cls=JSONEncoder)
    except Exception:
        logger.exception("order_referral_block_failed order_id=%s", order.pk)
        return {"available": False}
    return referral


def _order_response_body(*, order: Order, referral: dict, created_new: bool) -> dict:
    body: dict = {
        "id": order.pk,
        "status": order.status,
        "client_request_id": order.client_request_id,
        "total_amount": str(order.total_amount),
        "referral": referral,
    }
    body["quantity"] = sum(item.quantity for item in order.items.all())
    if hasattr(order, "delivery"):
        body["delivery"] = delivery_public_snapshot(order.delivery)
    elif order.pk:
        from delivery.models import Delivery

        delivery = Delivery.objects.filter(order_id=order.pk).first()
        if delivery is not None:
            body["delivery"] = delivery_public_snapshot(delivery)
    if not created_new:
        body["already_exists"] = True
    return body


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([OrderSubmitRateThrottle])
def api_v1_orders_create(request) -> Response:
    """
    Public order creation: validates input and always calls ``create_order``.
    Idempotent via ``client_request_id`` (see ``orders.services.create_order``).
    """
    body = request.data
    if not isinstance(body, dict):
        return Response(
            {"detail": "Un objet JSON est requis."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        order, created_new = submit_public_order_api(request, body)
    except ValidationError as exc:
        payload, code = _validation_response(exc)
        return Response(payload, status=code)

    product_id = body.get("product_id")
    try:
        product_id_int = int(product_id) if product_id is not None else None
    except (TypeError, ValueError):
        product_id_int = None

    referral = _referral_block(request, order=order, product_id=product_id_int)

    response_body = _order_response_body(
        order=order,
        referral=referral,
        created_new=created_new,
    )
    http_status = status.HTTP_201_CREATED if created_new else status.HTTP_200_OK
    return Response(response_body, status=http_status)
