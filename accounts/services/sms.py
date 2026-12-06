from __future__ import annotations


from accounts.services.house_shops import is_house_destination
from core.services.rate_limit import phone_fingerprint


def send_sms(phone: str, message: str) -> None:
    """Send SMS (mock: logs to stdout; replace with real provider in production).

    F-36 : le numero n'est jamais ecrit en clair (empreinte seulement).
    """
    if is_house_destination(phone):  # SPEC_06 R-M1
        return
    print(f"[SMS MOCK] {phone_fingerprint(phone)}: {message}")
