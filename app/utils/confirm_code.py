"""Confirming with the password and an emailed 6-digit code (not a sign-in), e.g. linking an owner. Same rules as
the sign-in code (app/utils/login_code.py).

    check_password(user, typed, scope)
    send(kind, account, payload, email=…)
    payload = check(kind, typed)

kind: "plink" (a person links) | "blink" (a business approves); payload ("biz:12") is kept with the code."""
import hashlib
import hmac
import secrets
import time
from datetime import timedelta

from flask import current_app, session

from app.extensions import db
from app.models.login_code import LoginCode
from app.models.mixins import as_utc, utcnow
from app.utils.login_code import masked

SESSION_KEY = "confirm_code"
PASSWORD_TRIES = 5                 # wrong passwords …
PASSWORD_WAIT = 15 * 60            # … then wait this many seconds


class ConfirmError(ValueError):
    pass


def _cfg(name, default):
    return current_app.config.get(name, default)


def _digest(row_token, code):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"confirm:{row_token}:{code}".encode(), hashlib.sha256).hexdigest()


def check_password(user, typed, scope):
    """The password of the person signed in. Too many wrong ones in this browser: wait PASSWORD_WAIT."""
    key = f"pw_fail:{scope}"
    fails, since = session.get(key, [0, 0])
    if fails >= PASSWORD_TRIES and time.time() - since < PASSWORD_WAIT:
        minutes = int((PASSWORD_WAIT - (time.time() - since)) // 60) + 1
        raise ConfirmError(f"Too many wrong passwords. Try again in {minutes} minutes.")
    if not typed or not user.check_password(typed):
        fails = 1 if time.time() - since >= PASSWORD_WAIT else fails + 1
        session[key] = [fails, time.time() if fails == 1 else since]
        raise ConfirmError("That password isn't right.")
    session.pop(key, None)


def send(kind, account, payload, *, subject, intro, business=None):
    """Email a new code to the account's address and remember it for this browser. Returns the message to show.
    Raises ConfirmError when it can't be emailed (then nothing can be confirmed)."""
    from app.utils.mail import send_email

    if not getattr(account, "email", None):
        raise ConfirmError("Your account has no email address, so we can't send you a code.")
    LoginCode.query.filter(LoginCode.expires_at < utcnow() - timedelta(days=1)).delete()
    minutes = _cfg("LOGIN_CODE_MINUTES", 10)
    row = LoginCode(token=secrets.token_urlsafe(32), kind=kind, account_id=account.id, code_hash="",
                    next_url=payload[:500], expires_at=utcnow() + timedelta(minutes=minutes))
    code = f"{secrets.randbelow(1_000_000):06d}"
    row.code_hash = _digest(row.token, code)
    db.session.add(row)
    db.session.commit()
    result = send_email(account.email, f"{subject}: {code}", wait=True, tone="security", business=business,
                        title="Your confirmation code", intro=intro, rows=[("Code", code, True)],
                        paragraphs=[f"It works for {minutes} minutes, once."],
                        note="If you didn't ask for this, don't share the code with anyone and change your password.")
    if result["sent"] is False and not current_app.testing:
        if current_app.debug and not current_app.config.get("MAIL_SERVER"):
            session[SESSION_KEY] = row.token
            return f"Email is switched off on this computer (MAIL_SERVER is empty), so here is your code: {code}"
        db.session.delete(row)
        db.session.commit()
        raise ConfirmError("We couldn't email your code. " + (result.get("reason") or "") + " Try again in a moment.")
    session[SESSION_KEY] = row.token
    return f"We sent a 6-digit code to {masked(account.email)}."


def pending(kind, account_id):
    """The code waiting to be typed in this browser, for this account, or None."""
    token = session.get(SESSION_KEY)
    row = LoginCode.query.filter_by(token=token, kind=kind, account_id=account_id).first() if token else None
    if row is None or row.used_at is not None or as_utc(row.expires_at) < utcnow():
        return None
    return row


def check(kind, account_id, typed):
    """The payload when the code is right. Each wrong code counts; ConfirmError says what to do."""
    row = pending(kind, account_id)
    if row is None:
        session.pop(SESSION_KEY, None)
        raise ConfirmError("This code has expired. Start again to get a new one.")
    typed = "".join(ch for ch in (typed or "") if ch.isdigit())
    if len(typed) == 6 and hmac.compare_digest(row.code_hash, _digest(row.token, typed)):
        row.used_at = utcnow()
        db.session.commit()
        session.pop(SESSION_KEY, None)
        return row.next_url
    row.tries += 1
    left = _cfg("LOGIN_CODE_TRIES", 5) - row.tries
    if left <= 0:
        row.used_at = utcnow()
        db.session.commit()
        session.pop(SESSION_KEY, None)
        raise ConfirmError("Too many wrong codes. Start again to get a new one.")
    db.session.commit()
    raise ConfirmError(f"That code isn't right. {left} tr{'ies' if left != 1 else 'y'} left.")


def resend_wait(kind, account_id):
    """Seconds still to wait before a new code can be sent (0 = now)."""
    row = pending(kind, account_id)
    if row is None:
        return 0
    wait = _cfg("LOGIN_CODE_RESEND_SECONDS", 60) - (utcnow() - as_utc(row.sent_at)).total_seconds()
    return int(wait) + 1 if wait > 0 else 0


def cancel():
    session.pop(SESSION_KEY, None)
