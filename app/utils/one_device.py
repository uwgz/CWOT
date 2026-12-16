"""One device at a time per person: a new sign-in signs out the others (all tabs of a browser are one sign-in). The
account keeps a key that changes at each sign-in; a session with an old key signs out, and the desktop app's other
tokens are revoked. Off with ONE_DEVICE = False (tests)."""
import secrets

from flask import current_app, flash, redirect, request, session, url_for
from flask_login import current_user

from app.extensions import db
from app.models.mixins import utcnow

KEY = "cw_device"


def on():
    return bool(current_app.config.get("ONE_DEVICE", True))


def _rows(user):
    return user.account.rows()


def signed_in_web(user):
    """The website just signed this person in: a new key, and the desktop app elsewhere is signed out."""
    if not on():
        return
    account = user.account
    account.session_key = secrets.token_hex(16)
    session[KEY] = account.session_key
    _revoke_tokens(user)


def signed_in_app(user, keep_token_hash=None):
    """The desktop app just signed this person in: the website and other computers are signed out."""
    if not on():
        return
    account = user.account
    account.session_key = secrets.token_hex(16)
    _revoke_tokens(user, keep_token_hash)


def _revoke_tokens(user, keep=None):
    from app.models import ApiToken

    ids = [r.id for r in _rows(user)]
    query = ApiToken.query.filter(ApiToken.user_id.in_(ids), ApiToken.revoked_at.is_(None))
    if keep:
        query = query.filter(ApiToken.token_hash != keep)
    query.update({ApiToken.revoked_at: utcnow()}, synchronize_session=False)


def check():
    """Before each website page: this browser's sign-in is still the person's latest one."""
    if not on() or not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
        return None
    if (request.blueprint or "") == "api" or request.endpoint in (None, "static"):
        return None
    # a page run for the desktop app (bridge): its token was already checked
    if request.environ.get("cw.bridged"):
        return None
    account = current_user.account
    mine = session.get(KEY)
    if account.session_key is None:                  # signed in before this rule: this device becomes the one
        account.session_key = mine or secrets.token_hex(16)
        session[KEY] = account.session_key
        db.session.commit()
        return None
    if mine == account.session_key:
        return None
    from app.routes.business.auth.routes import _sign_out
    _sign_out()
    flash("You were signed out because you signed in on another device. You can be signed in on one device at a time.",
          "info")
    return redirect(url_for("auth.login"))


def init_app(app):
    app.before_request(check)
