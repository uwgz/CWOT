"""The second step of every sign-in: a 6-digit code by email (business, Personal and platform alike).

    result = login_code.send("business", user, next_url)
    account_id, next_url = login_code.check("business", typed)    # LoginCodeError when wrong or expired

Codes are kept as keyed hashes in login_codes (the browser holds a random token); they work for LOGIN_CODE_MINUTES,
once, with LOGIN_CODE_TRIES tries. No email, no sign-in — except in local debug without MAIL_SERVER, where the code
is shown on the page."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from flask import current_app, session

from app.extensions import db
from app.models.login_code import LoginCode
from app.models.mixins import as_utc, utcnow
from app.utils.mail import send_email

SESSION_KEY = "login_code"
NAMES = {"business": "CountWell Business", "personal": "CountWell Personal", "platform": "the CountWell One platform"}


class LoginCodeError(ValueError):
    pass


def _cfg(name, default):
    return current_app.config.get(name, default)


def _digest(row_token, code):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{row_token}:{code}".encode(), hashlib.sha256).hexdigest()


def masked(email):
    """'jody.mukamana@gmail.com' -> 'jo•••••••••••@gmail.com' (enough to recognise it, not to learn it)."""
    name, _, domain = (email or "").partition("@")
    return (name[:2] + "•" * max(3, len(name) - 2) + "@" + domain) if domain else ""


def _email(kind, account, code):
    minutes = _cfg("LOGIN_CODE_MINUTES", 10)
    business = getattr(account, "business", None) if kind == "business" else None     # sent as the business
    sender = business.name if business is not None else "CountWell One"
    return send_email(account.email, f"Your {sender} sign-in code: {code}", wait=True, tone="security", business=business,
                      title="Your sign-in code",
                      intro=f"Someone entered the right password for your {sender if business is not None else NAMES[kind]} account. "
                            "To finish signing in, enter this code:",
                      rows=[("Code", code, True)],
                      paragraphs=[f"It works for {minutes} minutes, once."],
                      note="If this wasn't you, don't share the code with anyone and change your password: "
                           "someone knows it.")


def _show_instead_of_email(result):
    """Debug mode on your own computer with email switched off: show the code on the page."""
    return result["sent"] is False and current_app.debug and not current_app.config.get("MAIL_SERVER")


def issue(kind, account, next_url=None):
    """Make and email a code without touching the session. Returns (token, message or None); LoginCodeError when no
    code can reach the person."""
    if not getattr(account, "email", None):
        raise LoginCodeError("Your account has no email address, so we can't send your sign-in code. "
                             "Ask your administrator to add your email first.")
    LoginCode.query.filter(LoginCode.expires_at < utcnow() - timedelta(days=1)).delete()   # tidy old rows
    row = LoginCode(token=secrets.token_urlsafe(32), kind=kind, account_id=account.id, code_hash="",
                    next_url=(next_url or None) and next_url[:500],
                    expires_at=utcnow() + timedelta(minutes=_cfg("LOGIN_CODE_MINUTES", 10)))
    code = f"{secrets.randbelow(1_000_000):06d}"
    row.code_hash = _digest(row.token, code)
    db.session.add(row)
    db.session.commit()
    result = _email(kind, account, code)
    if result["sent"] is False and not current_app.testing:
        if _show_instead_of_email(result):
            return row.token, f"Email is switched off on this computer (MAIL_SERVER is empty), so here is your code: {code}"
        db.session.delete(row)
        db.session.commit()
        raise LoginCodeError("We couldn't email your sign-in code, so you can't sign in right now. "
                             f"{result.get('reason') or ''} Try again in a moment.".strip())
    return row.token, None


def send(kind, account, next_url=None):
    """Start the code step for an account whose password was right (the token goes in the browser's session).
    Returns the message to show (or None). Raises LoginCodeError when no code can reach the person."""
    token, shown = issue(kind, account, next_url)
    session[SESSION_KEY] = token
    return shown


def pending(kind, token=None):
    """The code waiting to be typed for this kind of sign-in, or None. token: the desktop app's own (else the
    browser's session)."""
    token = token if token is not None else session.get(SESSION_KEY)
    row = LoginCode.query.filter_by(token=token, kind=kind).first() if token else None
    if row is None or row.used_at is not None or as_utc(row.expires_at) < utcnow():
        return None
    return row


def check(kind, typed, token=None):
    """(account id, next url) when the code is right. Each wrong code counts; LoginCodeError says what to do."""
    in_session = token is None
    row = pending(kind, token)
    if row is None:
        if in_session:
            session.pop(SESSION_KEY, None)
        raise LoginCodeError("This code has expired. Sign in again to get a new one.")
    typed = "".join(ch for ch in (typed or "") if ch.isdigit())
    if len(typed) == 6 and hmac.compare_digest(row.code_hash, _digest(row.token, typed)):
        row.used_at = utcnow()
        db.session.commit()
        if in_session:
            session.pop(SESSION_KEY, None)
        return row.account_id, row.next_url
    row.tries += 1
    left = _cfg("LOGIN_CODE_TRIES", 5) - row.tries
    if left <= 0:
        row.used_at = utcnow()          # burnt: start again with the password
        db.session.commit()
        if in_session:
            session.pop(SESSION_KEY, None)
        raise LoginCodeError("Too many wrong codes. Sign in again to get a new one.")
    db.session.commit()
    raise LoginCodeError(f"That code isn't right. {left} tr{'ies' if left != 1 else 'y'} left.")


def _renew(kind, token):
    """The pending row, if a new code may be sent now (the old one is then burnt)."""
    row = pending(kind, token)
    if row is None:
        raise LoginCodeError("This sign-in has expired. Sign in again.")
    wait = _cfg("LOGIN_CODE_RESEND_SECONDS", 60) - (utcnow() - as_utc(row.sent_at)).total_seconds()
    if wait > 0:
        raise LoginCodeError(f"Wait {int(wait) + 1} seconds before asking for a new code.")
    row.used_at = utcnow()
    db.session.commit()
    return row


def resend(kind, account):
    """A new code for the same sign-in (the old one stops working). Returns the message to show."""
    row = _renew(kind, None)
    shown = send(kind, account, row.next_url)
    return shown or f"A new code is on its way to {masked(account.email)}."


def resend_token(kind, account, token):
    """resend() for the desktop app: returns (the new token, the message to show)."""
    row = _renew(kind, token)
    new_token, shown = issue(kind, account, row.next_url)
    return new_token, shown or f"A new code is on its way to {masked(account.email)}."


def cancel():
    session.pop(SESSION_KEY, None)
