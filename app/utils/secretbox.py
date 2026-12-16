"""Small secrets encrypted in the database (payment detail numbers) with Fernet. Key: PAYMENT_DETAILS_KEY, else
SECRET_KEY; changing it makes saved values unreadable ("can't be read")."""
import base64
import hashlib

from flask import current_app


def _box():
    from cryptography.fernet import Fernet

    secret = current_app.config.get("PAYMENT_DETAILS_KEY") or current_app.config["SECRET_KEY"]
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"countwell-payment-details:{secret}".encode()).digest()))


def seal(text):
    return _box().encrypt((text or "").encode()).decode()


def open_sealed(token):
    """The text, or None when it can't be read (another key)."""
    from cryptography.fernet import InvalidToken

    try:
        return _box().decrypt((token or "").encode()).decode()
    except (InvalidToken, ValueError):
        return None


def last_digits(number):
    """What others may see of a number: the last 4 digits ("•••• 4821"); for an email or a username, its first two
    letters ("ja•••@•••")."""
    digits = "".join(ch for ch in number if ch.isdigit())
    if len(digits) >= 4 and len(digits) >= len(number.replace(" ", "").replace("+", "").replace("-", "")) - 2:
        return "•••• " + digits[-4:]
    if "@" in number:
        return number[:2] + "•••@•••"
    return number[:2] + "•••"
