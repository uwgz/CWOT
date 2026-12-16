"""CountWell Personal sign-in rules: wrong-password lockout, reset limits and signed links (app/utils/tokens.py):
personal-reset (PASSWORD_RESET_MINUTES) and personal-invite (PERSONAL_INVITE_DAYS); both end when the password
changes."""
import time
from datetime import timedelta

from flask import current_app, session, url_for
from flask_login import login_user
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils import ratelimit
from app.models import PersonalPasswordReset, PersonalUser
from app.models.mixins import utc_naive
from app.routes.personal.notifications import services as notify
from app.utils.mail import absolute, send_email
from app.utils.tokens import make_reset_token, read_reset_token
from config import PERSONAL_INVITE_DAYS

RESET_PURPOSE, INVITE_PURPOSE = "personal-reset", "personal-invite"
MAX_RESETS_PER_DAY = 3
# too many wrong passwords for one email from one address lock that pair a few minutes (app/utils/ratelimit.py)
MAX_TRIES, LOCK_SECONDS = 5, 300

# Checked when the email is unknown, so a missing account takes as long to answer as a wrong password
_DUMMY_HASH = generate_password_hash("not-a-real-password")



class AuthError(ValueError):
    """A sign-in that can't go ahead; the message is shown on the page."""


def _reset_minutes():
    return current_app.config.get("PASSWORD_RESET_MINUTES", 60)


# ---- logging in -------------------------------------------------------------------------------

def _email_part(email):
    return ratelimit.hashed("personal-signin", (email or "").lower())[:12]


def _who(key):
    """(address, email) -> "<email hash>.<address hash>": all the locks of one email can be lifted together."""
    address, email = key
    return f"{_email_part(email)}.{ratelimit.hashed(address)[:11]}"


def _unlock(email):
    """Lift every sign-in pause of this email, from any address (after a password reset)."""
    from app.models import RateHit

    RateHit.query.filter(RateHit.key.like(f"password:{_email_part(email)}.%")).delete(synchronize_session=False)


def _locked(key):
    return ratelimit.peek("password", who=_who(key)) >= MAX_TRIES


def _failed(key):
    return ratelimit.hit("password", who=_who(key))


def authenticate(email, password, address):
    """The user for this email and password, or AuthError. Five wrong tries pause that email from that address."""
    key = (address, email)
    if _locked(key):
        raise AuthError("Too many attempts. Wait a few minutes and try again.")
    user = PersonalUser.query.filter_by(email=email).first()
    if user is None:
        check_password_hash(_DUMMY_HASH, password or "")   # as slow as a wrong password: nobody learns who has an account
    if user and check_password_hash(user.password, password):
        ratelimit.forget("password", who=_who(key))
        if user.switched_off:           # the right password, but the platform switched the account off
            raise AuthError("Your CountWell Personal subscription isn't paid, so your account is switched off. "
                            "Your data is safe — pay the CountWell One team to switch it back on."
                            if user.off_reason == "unpaid" else
                            "Your CountWell Personal account is switched off. Contact the CountWell One team.")
        return user
    tries = _failed(key)
    if user and tries == MAX_TRIES:     # this attempt tripped the lockout: tell the owner
        notify.add(user, "security", "Log-in paused after failed attempts",
                   f"A wrong password was entered {MAX_TRIES} times for your account. "
                   f"Log-ins from that address are paused for {LOCK_SECONDS // 60} minutes.",
                   level="danger", endpoint="personal.settings.index",
                   key=f"lockout:{user.id}:{int(time.time() // LOCK_SECONDS)}")
    raise AuthError("Email or password is incorrect.")


def start_session(user):
    """A fresh session on every login, so a cookie from before login is worthless."""
    session.clear()
    session.permanent = True
    login_user(user)
    session["last"] = time.time()                  # the idle clock (app/utils/session_guard.py)


# ---- forgot password --------------------------------------------------------------------------

def _reset_wait(email, user):
    """(seconds to wait, reason) before another reset email may go to this address; (0, None) if allowed."""
    now = utc_naive()
    rows = (PersonalPasswordReset.query
            .filter(PersonalPasswordReset.email == email, PersonalPasswordReset.created_at >= now - timedelta(days=1))
            .order_by(PersonalPasswordReset.created_at.asc()).all())
    waits = {}
    if len(rows) >= MAX_RESETS_PER_DAY:   # a slot frees up when the oldest counted email turns 24 hours old
        waits["limit"] = (rows[len(rows) - MAX_RESETS_PER_DAY].created_at + timedelta(days=1) - now).total_seconds()
    if rows:
        last = rows[-1]
        unused = user is None or last.pw_tail == user.password[-12:]   # the link dies when the password changes
        left = (last.created_at + timedelta(minutes=_reset_minutes()) - now).total_seconds()
        if unused and left > 0:
            waits["link"] = left
    if not waits:
        return 0, None
    if "limit" in waits:
        return max(waits.values()), "limit"
    return waits["link"], "link"


def request_reset(email):
    """Email a reset link if the address has an account, saying nothing either way. At most MAX_RESETS_PER_DAY, and
    none while the last link still works."""
    user = PersonalUser.query.filter_by(email=email).first()
    if _reset_wait(email, user)[0] > 0:
        return
    PersonalPasswordReset.query.filter(PersonalPasswordReset.created_at < utc_naive() - timedelta(days=2)).delete()
    record = PersonalPasswordReset(email=email, user_id=user.id if user else None,
                                   pw_tail=user.password[-12:] if user else "")
    db.session.add(record)
    db.session.commit()   # recorded before sending, so two quick clicks cannot both send
    if user:
        minutes = _reset_minutes()
        result = send_email(user.email, "Reset your CountWell Personal password", wait=True, tone="security",
                            title="Choose a new password",
                            intro="Someone asked to reset the password of your CountWell Personal account.",
                            button=("Choose a new password", reset_link(user)),
                            paragraphs=[f"The link works for {minutes} minutes, once."],
                            note="If this wasn't you, ignore this email: your password stays the same.")
        if result["sent"] is False and current_app.config.get("MAIL_SERVER"):
            db.session.delete(record)   # a failed send should not use up the daily allowance
            db.session.commit()


def reset_link(user):
    return absolute(url_for("personal.auth.reset_password", token=make_reset_token(RESET_PURPOSE, user)))


def invite_link(user):
    """A link that works for PERSONAL_INVITE_DAYS to choose a password: for a new account, or for an heir."""
    return absolute(url_for("personal.auth.reset_password", token=make_reset_token(INVITE_PURPOSE, user)))


def user_from_token(token):
    """The person a reset or invite link is for, or None if it is forged, expired or already used."""
    load = lambda i: db.session.get(PersonalUser, i) if isinstance(i, int) else None   # noqa: E731
    return (read_reset_token(RESET_PURPOSE, token, load)
            or read_reset_token(INVITE_PURPOSE, token, load, minutes=PERSONAL_INVITE_DAYS * 24 * 60))


def set_new_password(user, password):
    user.set_password(password)
    notify.add(user, "security", "Your password was changed",
               "It was changed with a link sent to your email. If this was not you, reset it again "
               "and check who has access to your email account.",
               level="warning", endpoint="personal.settings.index", commit=False)
    db.session.commit()
    try:
        _unlock(user.email)   # lift any sign-in pause caused by forgetting the old password
        db.session.commit()
    except Exception:  # noqa: BLE001 — the pause just runs out
        db.session.rollback()
