"""Every form is saved once. public/static/js/submit-once.js gives each form a one-time token (_once) and disables
its buttons; here the first request with a token records it (SubmitOnce) and a repeat is not run (back with a note,
or 409). Requests without a token (the desktop app) are untouched."""
import re
from datetime import timedelta

from flask import flash, jsonify, redirect, request, session
from sqlalchemy.exc import IntegrityError

FIELD = "_once"
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{12,64}$")
ALREADY = "That was already sent, and it was saved once."


def _who():
    from flask_login import current_user

    if getattr(current_user, "is_authenticated", False):
        return f"{getattr(current_user, 'kind', 'business')}{current_user.id}"
    return (session.get("_id") or request.remote_addr or "anon")[:24]


def _before():
    if request.method != "POST" or not request.content_type or "form" not in request.content_type:
        return None
    token = request.form.get(FIELD, "")
    if not _TOKEN.match(token):
        return None
    from app.extensions import db
    from app.models import SubmitOnce

    key = f"{_who()}:{token}"[:96]
    try:
        db.session.add(SubmitOnce(key=key))
        db.session.commit()
        return None
    except IntegrityError:
        db.session.rollback()
    except Exception:  # noqa: BLE001 — the table doesn't exist yet: never block a form because of this
        db.session.rollback()
        return None
    if request.accept_mimetypes.best == "application/json" or request.headers.get("X-Requested-With"):
        return jsonify(ok=False, error=ALREADY), 409
    flash(ALREADY, "info")
    back = request.referrer or ""
    same_site = back.startswith(request.host_url) or (back.startswith("/") and not back.startswith("//"))
    return redirect(back if same_site else "/", 303)


def forget_old(now=None):
    """Tokens older than a day go (the daily tidy)."""
    from app.models import SubmitOnce
    from app.models.mixins import utcnow

    SubmitOnce.query.filter(SubmitOnce.created_at < (now or utcnow()) - timedelta(days=1)).delete(synchronize_session=False)


def init_app(app):
    app.before_request(_before)
