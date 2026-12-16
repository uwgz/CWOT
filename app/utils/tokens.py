"""Signed "Forgot password?" links: the account id and a fingerprint of the password, signed with SECRET_KEY. They
expire (PASSWORD_RESET_MINUTES) and end when the password changes."""
import hashlib

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


def _serializer(purpose):
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=f"countwell-{purpose}")


def _fingerprint(password_hash):
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


def make_reset_token(purpose, account):
    """purpose: 'user-reset', 'platform-reset', 'personal-reset' or 'personal-invite' (a 30-day link to choose a
    first password, also sent to an heir); account has .id and .password_hash."""
    return _serializer(purpose).dumps({"id": account.id, "fp": _fingerprint(account.password_hash)})


def read_reset_token(purpose, token, load, minutes=None):
    """The account the link is for, or None if it is forged, expired or already used.
    load(id) returns the account (or None). minutes: how long the link works (default PASSWORD_RESET_MINUTES)."""
    minutes = minutes or current_app.config.get("PASSWORD_RESET_MINUTES", 60)
    try:
        data = _serializer(purpose).loads(token, max_age=minutes * 60)
    except (SignatureExpired, BadSignature):
        return None
    account = load(data.get("id")) if isinstance(data, dict) else None
    if account is None or data.get("fp") != _fingerprint(account.password_hash):
        return None
    return account
