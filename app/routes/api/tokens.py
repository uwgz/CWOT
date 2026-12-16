"""Desktop app tokens: made at the end of the sign-in, checked on every request (see app/models/api_token.py)."""
import hashlib
import secrets
from datetime import timedelta

from flask import current_app, request

from app.extensions import db
from app.models import ApiToken
from app.models.mixins import as_utc, utcnow

PREFIX = "cw1_"
EXPIRES_DAYS = 30            # sign in again at least once a month, even when the app is used every day
TOUCH_EVERY = 60             # seconds: "last used" is written at most once a minute


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def password_mark(user):
    return hashlib.sha256((user.password_hash or "").encode()).hexdigest()[:16]


def create(user, device=""):
    """A new token for this person. Returns the token itself: shown once to the app, never stored."""
    raw = PREFIX + secrets.token_urlsafe(32)
    now = utcnow()
    db.session.add(ApiToken(token_hash=_hash(raw), user_id=user.id, business_id=user.business_id,
                            device=(device or "Desktop app")[:80], password_mark=password_mark(user),
                            created_at=now, last_used_at=now, expires_at=now + timedelta(days=EXPIRES_DAYS)))
    return raw


def revoke(row):
    row.revoked_at = utcnow()


def from_request():
    """(token row, None) for a usable "Authorization: Bearer …", else (None, why — in words for people)."""
    header = request.headers.get("Authorization", "")
    raw = header[7:].strip() if header[:7].lower() == "bearer " else ""
    if not raw.startswith(PREFIX):
        return None, "Please sign in."
    row = ApiToken.query.filter_by(token_hash=_hash(raw)).first()
    now = utcnow()
    if row is None or row.revoked_at is not None:
        return None, "You were signed out. Please sign in again."
    user = row.user
    idle = (now - as_utc(row.last_used_at)).total_seconds()
    problem = None
    if as_utc(row.expires_at) <= now:
        problem = "Your sign-in is more than 30 days old. Please sign in again."
    elif idle > current_app.config.get("IDLE_TIMEOUT", 3600):
        problem = "You were signed out after 60 minutes without activity. Please sign in again."
    elif user is None or user.business is None:
        problem = "Your account or your business is switched off."
    elif not user.is_active:
        problem = user.off_reason
    elif row.password_mark != password_mark(user):
        problem = "Your password changed. Please sign in again with the new one."
    if problem:
        revoke(row)
        db.session.commit()
        return None, problem
    if idle >= TOUCH_EVERY and not request.headers.get("X-CW-Background"):   # (the app checking, not the person)
        row.last_used_at = now
        db.session.commit()
    return row, None


def forget_old():
    """Tokens that can't be used any more, a week after: removed (the daily job)."""
    cutoff = utcnow() - timedelta(days=7)
    return (ApiToken.query.filter((ApiToken.expires_at < cutoff) | (ApiToken.revoked_at < cutoff))
            .delete(synchronize_session=False))
