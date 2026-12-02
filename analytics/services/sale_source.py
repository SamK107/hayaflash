"""F12 : marquer les liens de vente et enregistrer la source d'une commande.

Collecte seule : aucune lecture ni aucun ecran pour le moment. Aucun cookie,
aucun traceur, aucune donnee de cliente.
"""

from __future__ import annotations

import logging
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.db import transaction

from analytics import models

logger = logging.getLogger(__name__)

SOURCE_PARAM = "s"


def normalize_sale_source(raw: object) -> str:
    """Seules les valeurs exactes ``wa``, ``qr``, ``marche`` ; tout le reste : direct."""
    declared = {models.SaleSource.WHATSAPP, models.SaleSource.QR, models.SaleSource.MARKET}
    if isinstance(raw, str) and raw in declared:
        return str(raw)
    return str(models.SaleSource.DIRECT)


def with_sale_source(url: str, source: str) -> str:
    """Ajoute (ou remplace) ``s``, en gardant les autres parametres et l'ancre."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != SOURCE_PARAM]
    query.append((SOURCE_PARAM, str(source)))
    return urlunsplit(parts._replace(query=urlencode(query)))


def record_order_source(order, raw: object) -> None:
    """Best-effort : une commande n'echoue JAMAIS a cause de F12."""
    try:
        with transaction.atomic():
            models.OrderSource.objects.get_or_create(
                order=order, defaults={"source": normalize_sale_source(raw)}
            )
    except Exception:
        logger.exception("Source de la commande %s non enregistrée", getattr(order, "pk", None))
