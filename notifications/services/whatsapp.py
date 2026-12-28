"""Service WhatsApp — lien wa.me en V1, WhatsApp Business API en V1.1."""

import logging
import urllib.parse

logger = logging.getLogger(__name__)


def format_fcfa(amount) -> str:
    """40000 -> '40 000' (meme separateur que le filtre web ``thousands``)."""
    return f"{int(amount):,}".replace(",", " ")


def _items_text(order) -> str:
    return "\n".join(
        f"  - {item.product_name_snapshot} x{item.quantity} — {format_fcfa(item.price_snapshot * item.quantity)} FCFA"
        for item in order.items.all()
    )


def international_digits(phone: str | None) -> str:
    """Numero pour wa.me : chiffres avec indicatif. 8 chiffres sans indicatif = Mali."""
    raw = (phone or "").strip()
    digits = "".join(c for c in raw if c.isdigit())
    if digits.startswith("00") and len(digits) > 10:
        return digits[2:]
    if len(digits) == 8 and not raw.startswith("+"):
        return f"223{digits}"
    return digits


def build_confirmation_request_message(
    order, *, shop_name: str, url: str, payment_phone: str = "", payment_text: str = ""
) -> str:
    """Demande de confirmation envoyee a la main par la personne qui gere la commande (SPEC_06 F1.3)."""
    if payment_text:  # regle 9 : boutique maison, aucun numero
        payment = f"{payment_text}\n"
    else:
        detail = (
            f"Numéro qui recevra le paiement (Orange Money) : {payment_phone}\n"
            if payment_phone
            else "La boutique te contactera pour le paiement.\n"
        )
        payment = f"Paiement à la livraison.\n{detail}"
    return (
        f"Bonjour {order.customer_name},\n\n"
        f"Merci pour ta commande chez {shop_name} :\n"
        f"{_items_text(order)}\n\n"
        f"Total : {format_fcfa(order.total_amount)} FCFA\n"
        f"{payment}\n"
        f"Confirme ta commande ici : {url}\n\n"
        f"Commande via HayaFlash"
    )


def build_whatsapp_order_message(order) -> str:
    """Construit le message de confirmation commande pour WhatsApp."""
    items_text = _items_text(order)
    return (
        f"Commande confirmee !\n\n"
        f"Bonjour {order.customer_name},\n\n"
        f"Votre commande a bien ete enregistree :\n"
        f"{items_text}\n\n"
        f"Total : {format_fcfa(order.total_amount)} FCFA\n\n"
        f"Paiement a la livraison.\n\n"
        f"Commande via HayaFlash"
    )


def build_whatsapp_share_url(phone: str, message: str) -> str:
    """Retourne un lien wa.me pour envoyer un message WhatsApp."""
    encoded = urllib.parse.quote(message)
    clean_phone = phone.replace("+", "").replace(" ", "").replace("-", "")
    return f"https://wa.me/{clean_phone}?text={encoded}"
