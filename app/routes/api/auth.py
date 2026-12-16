"""Sign in from the desktop app: the same three steps as the website.

    POST /api/v1/auth/business   {"business": "onetransport"}                       -> the business (name, logo, colours)
    POST /api/v1/auth/password   {"business", "username", "password", "device"}     -> {"challenge", "email"} (a code is emailed)
    POST /api/v1/auth/code       {"challenge", "code"}                              -> {"token", "me": …}
    POST /api/v1/auth/resend     {"challenge"}                                      -> {"challenge", "message"}
    POST /api/v1/auth/logout                                                         (the token stops working)
"""
from datetime import timedelta

from flask import g, request

from app.extensions import db
from app.models import Business, User
from app.models.mixins import as_utc, utcnow
from app.routes.api import bp, error, no_desktop
from app.utils import login_code
from app.utils.audit import audit
from app.utils.security import slow_no_account


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def business_card(business):
    from flask import url_for

    from app.routes.business.media import logo_url
    from app.utils.colors import colors_of, css_vars

    logo = logo_url(business)
    return {"name": business.name, "username": business.username, "currency": business.currency,
            "logo": url_for("media.logo", username=business.username, v=business.logo_version, _external=True)
            if logo else None,
            "colors": colors_of(business),
            "manufacturing": bool(business.company.manufacturing),     # Settings → Manufacturing
            # the business's own colours as the website writes them ("--c-brand: #f97316; …"), light and dark
            "css": list(css_vars(business) or ("", ""))}


def _off_message(username):
    off = Business.query.filter_by(username=username, is_active=False).first()
    if off and off.off_reason == "unpaid":
        return ("This business is switched off because its CountWell One subscription isn't paid. "
                "Your data is safe — pay the platform administrator to switch it back on.")
    if off:
        return "This business is switched off. Contact the platform administrator."
    return "We couldn't find a business with that username. Check the spelling."


@bp.route("/health")
def health():
    """For the app to check it can reach CountWell One."""
    return {"ok": True}


@bp.route("/auth/business", methods=["POST"])
def business():
    username = str(_body().get("business") or "").strip().lower()
    found = Business.find(username)
    if found is None:
        return error(404, "no_business", _off_message(username))
    from app.utils.offline_lock import active_session
    if no_desktop(found) and active_session(found.id) is None:   # (its offline person may still come back)
        return error(403, "no_desktop", no_desktop(found))
    return {"business": business_card(found)}


@bp.route("/auth/password", methods=["POST"])
def password():
    from flask import current_app

    data = _body()
    found = Business.find(str(data.get("business") or "").strip().lower())
    if found is None:
        return error(404, "no_business", _off_message(str(data.get("business") or "").strip().lower()))
    username = User.normalize_username(str(data.get("username") or ""))
    typed = str(data.get("password") or "")[:200]
    if not username or not typed:
        return error(422, "missing", "Enter your username and your password.")
    cfg, now = current_app.config, utcnow()
    from app.utils.branch_access import find_account
    user = find_account(found, username)
    if no_desktop(found) and not (user and no_desktop(found, user) is None):
        return error(403, "no_desktop", no_desktop(found))         # (its offline person may still come back)
    if user and user.is_locked(now):
        minutes = max(1, int((as_utc(user.locked_until) - now).total_seconds() // 60) + 1)
        return error(423, "locked", f"Too many wrong attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")
    if user and not user.is_active and user.check_password(typed):      # switched off: said after the right password
        return error(403, "switched_off", user.off_reason)
    if user and user.is_active and user.check_password(typed):
        if no_desktop(found, user):                     # only after the password: who has a code stays private
            return error(403, "no_desktop", no_desktop(found, user))
        user.failed_logins, user.locked_until = 0, None
        db.session.commit()
        try:
            challenge, shown = login_code.issue("business", user)
        except login_code.LoginCodeError as e:
            return error(503, "no_code", str(e))
        return {"challenge": challenge, "email": login_code.masked(user.email), "message": shown}
    if user is None:
        slow_no_account(typed)
    else:
        user.failed_logins += 1
        if user.failed_logins >= cfg["MAX_FAILED_LOGINS"]:
            user.locked_until = now + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
            user.failed_logins = 0
            audit("account_locked", user=user)
        db.session.commit()
    return error(401, "wrong_password", "Incorrect username or password.")


def _code_user(challenge):
    row = login_code.pending("business", challenge or "")
    user = db.session.get(User, row.account_id) if row else None
    return user if user and user.is_active else None


@bp.route("/auth/code", methods=["POST"])
def code():
    from app.routes.api import tokens
    from app.routes.api.me import me_payload

    data = _body()
    challenge = str(data.get("challenge") or "")
    user = _code_user(challenge)
    if user is None:
        return error(410, "expired", "This sign-in has expired. Sign in again to get a new code.")
    try:
        login_code.check("business", str(data.get("code") or ""), token=challenge)
    except login_code.LoginCodeError as e:
        gone = login_code.pending("business", challenge) is None
        return error(410 if gone else 422, "expired" if gone else "wrong_code", str(e))
    token = tokens.create(user, str(data.get("device") or "Windows desktop app"))
    from app.utils import one_device
    one_device.signed_in_app(user, keep_token_hash=tokens._hash(token))   # signed out everywhere else
    user.last_login_at = utcnow()
    g._login_user = user
    audit("sign_in", "desktop app", user=user)
    db.session.commit()
    return {"token": token, "me": me_payload(user)}


@bp.route("/auth/resend", methods=["POST"])
def resend():
    challenge = str(_body().get("challenge") or "")
    user = _code_user(challenge)
    if user is None:
        return error(410, "expired", "This sign-in has expired. Sign in again.")
    try:
        new, message = login_code.resend_token("business", user, challenge)
    except login_code.LoginCodeError as e:
        return error(429 if "Wait" in str(e) else 410, "resend", str(e))
    return {"challenge": new, "message": message}


@bp.route("/auth/logout", methods=["POST"])
def logout():
    from app.routes.api import tokens

    tokens.revoke(g.api_token)
    audit("sign_out", "desktop app")
    db.session.commit()
    return {"ok": True}
