"""Sign people out after IDLE_TIMEOUT (60 minutes) without activity, everywhere alike. The sign-in page then brings
them back (?timeout=1&next=/onetransport/finance/). Pages, buttons and typing (POST /keepalive) are activity;
background checks are not."""
import time

from flask import has_request_context, redirect, request, session, url_for
from flask_login import current_user, logout_user

from app.utils.security import safe_next_url
from config import IDLE_TIMEOUT

GRACE_SECONDS = 30          # the page's own timer fires first; this covers slow clocks and closed tabs (pages only:
                            # a background check or keep-alive gets no grace, see guard)
PLATFORM_KEY = "platform_admin_id"
LOGIN_ENDPOINTS = {"auth.login", "workspace_login", "workspace_code", "workspace_forgot", "platform.login", "platform.code",
                   "personal.auth.login", "personal_code"}
NOT_ACTIVITY = {"personal.notifications.poll", "notifications.poll", "notifications.changed"}     # the page checking, not the person
NOT_A_PAGE = LOGIN_ENDPOINTS | NOT_ACTIVITY | {"keepalive"}
LOGIN = {"business": "workspace_login", "personal": "personal.auth.login", "platform": "platform.login"}
HOME = {"business": "home", "personal": "personal.dashboard.index", "platform": "platform.index"}


def _who():
    """'business', 'personal', 'platform' or None (nobody signed in)."""
    kind = getattr(current_user, "kind", "") if current_user.is_authenticated else ""
    if kind in ("business", "personal"):
        return kind
    if session.get(PLATFORM_KEY):
        return "platform"
    return None


def _came_from():
    """The page to come back to: this one when it's a page, else the page that sent this request."""
    if request.method == "GET" and request.endpoint not in NOT_A_PAGE:
        path = request.full_path.rstrip("?")
    else:
        from urllib.parse import urlparse
        ref = urlparse(request.referrer or "")
        path = ref.path + ("?" + ref.query if ref.query else "") if ref.netloc == request.host else None
    return safe_next_url(path)


def _account(who):
    """The signed-in account (business user, Personal user or platform administrator)."""
    if who in ("business", "personal"):
        return current_user._get_current_object()
    from app.extensions import db
    from app.models import PlatformAdmin

    return db.session.get(PlatformAdmin, session.get(PLATFORM_KEY))


def _close_for_good(who, now):
    """Remember the session's last activity on the account, so a copy of it brought back later by a request still on
    its way is refused too."""
    from app.extensions import db

    try:
        account = _account(who)
        if account is not None:
            account.idle_out = max(account.idle_out or 0, session.get("last", now - IDLE_TIMEOUT))
            db.session.commit()
    except Exception:  # noqa: BLE001 — never block the sign-out itself
        db.session.rollback()


def _stale(who, now):
    """A copy of a session already signed out after inactivity (see _close_for_good)."""
    try:
        account = _account(who)
    except Exception:  # noqa: BLE001 — (the column may not exist yet)
        return False
    out = getattr(account, "idle_out", None)
    return bool(out) and session.get("last", now) <= out


def _sign_out(who):
    business_id = current_user.business_id if who == "business" else None
    session.clear()
    if who in ("business", "personal"):
        logout_user()
    if who == "business":
        session["login_business_id"] = business_id        # straight back to the username + password step


def login_url(who, **args):
    """The sign-in page to come back to; a business user's is their business's own: /onetransport/login/."""
    if who == "business":
        args["biz"] = current_user.business.company.username
    return url_for(LOGIN[who], **args)


def guard():
    if request.endpoint in (None, "static") or request.blueprint == "api":
        return None                       # (the desktop app's API has its own 60 minutes: app/routes/api/tokens.py)
    who = _who()
    if who is None:
        return None
    now = time.time()
    idle = now - session.get("last", now)
    # The page's own timer sends people to the sign-in with ?timeout=1 when they stopped using it
    timer_fired = request.endpoint in LOGIN_ENDPOINTS and bool(request.args.get("timeout"))
    grace = 0 if request.endpoint in NOT_ACTIVITY or request.endpoint == "keepalive" else GRACE_SECONDS
    timed_out = idle > IDLE_TIMEOUT + grace or (timer_fired and idle >= IDLE_TIMEOUT - 60)
    if timed_out or _stale(who, now):
        back = _came_from()
        target = login_url(who, timeout=1, next=back)     # worked out while we still know who it was
        if timed_out:
            _close_for_good(who, now)
        _sign_out(who)
        if request.endpoint in LOGIN_ENDPOINTS:
            return None                                   # the sign-in page itself: show it
        if request.method != "GET" or request.accept_mimetypes.best == "application/json":
            return ("Signed out after inactivity", 401)
        return redirect(target)
    if who in ("business", "personal"):
        mark, saved = password_mark(current_user), session.get(PASSWORD_KEY)
        if saved and mark and saved != mark and _same_person(saved, mark):
            # the password changed elsewhere: every other device is signed out
            target = login_url(who)
            _sign_out(who)
            if request.endpoint in LOGIN_ENDPOINTS:
                return None
            if request.method != "GET" or request.accept_mimetypes.best == "application/json":
                return ("Signed out: the password changed", 401)
            return redirect(target)
    session.permanent = True        # the cookie survives closing the tab
    if timer_fired:
        # another tab kept you active: you are still signed in, so carry on where you were
        return redirect(safe_next_url(request.args.get("next")) or url_for(HOME[who]))
    if request.endpoint not in NOT_ACTIVITY:
        session["last"] = now
        if who == "personal":
            from app.routes.personal.settings.services import note_activity

            note_activity(current_user)                   # the "are you still there?" check for heirs
        elif who == "business":
            note_seen(current_user)                       # Employees → Last seen (live / hours ago)
    return None


PASSWORD_KEY = "pw"


def password_mark(user):
    """Who the person is and a short fingerprint of their password hash (never the hash itself), kept in their
    session: "business:12:3fa9c0d1e2b4"."""
    import hashlib

    h = getattr(user, "password_hash", None) or getattr(user, "password", None)
    if not isinstance(h, str) or not h:
        return None
    return f"{getattr(user, 'kind', '')}:{user.id}:{hashlib.sha256(h.encode()).hexdigest()[:12]}"


def _same_person(a, b):
    return a.rsplit(":", 1)[0] == b.rsplit(":", 1)[0]


def keep_password_mark(response):
    """After each request of a signed-in person: remember their password's fingerprint in their session. If this
    request changed the password, this device keeps working with the new one; the others are signed out."""
    try:
        if request.blueprint == "api":
            return response
        if current_user and current_user.is_authenticated and getattr(current_user, "kind", "") in ("business", "personal"):
            mark = password_mark(current_user)
            if mark and session.get(PASSWORD_KEY) != mark:
                session[PASSWORD_KEY] = mark
    except Exception:  # noqa: BLE001 — never break a page for this
        pass
    return response


SEEN_EVERY = 60             # seconds: write "last seen" at most once a minute per person


PHONE_HINTS = ("mobi", "android", "iphone", "ipad", "ipod", "windows phone", "silk/", "kindle")


def device_of_request():
    """"app" for the Windows app (its API), "phone" for a phone or tablet browser, else "computer"."""
    from flask import request

    if request.path.startswith("/api/"):
        return "app"
    agent = (request.headers.get("User-Agent") or "").lower()
    if any(h in agent for h in PHONE_HINTS) or (request.headers.get("Sec-CH-UA-Mobile") == "?1"):
        return "phone"
    return "computer"


def note_seen(user, device=None):
    """A business user did something: keep users.last_seen_at and the device it was on (at most once a minute,
    or straight away when the device changes; one small UPDATE)."""
    from datetime import datetime, timezone

    from app.extensions import db
    from app.models import User
    from app.models.mixins import as_utc

    now = datetime.now(timezone.utc)
    device = device or device_of_request()
    last = as_utc(getattr(user, "last_seen_at", None))
    if last and (now - last).total_seconds() < SEEN_EVERY and getattr(user, "last_device", None) == device:
        return
    from flask import g

    try:
        # saved after the page (save_seen): saving now would reload everything already loaded
        db.session.execute(db.update(User).where(User.id == user.id).values(last_seen_at=now, last_device=device)
                           .execution_options(synchronize_session=False))
        user.__dict__["last_device"] = device
        user.__dict__["last_seen_at"] = now               # (not a change for the session to save a second time)
        g.cw_seen_dirty = True
    except Exception:  # noqa: BLE001 — never stop a page because of this
        db.session.rollback()


def save_seen(response):
    """After a page that only shows things (GET): save the "last seen" written above. Forms save it with their own
    save; a form that saved nothing drops it, and the next page writes it again."""
    from flask import g

    from app.extensions import db

    if not g.pop("cw_seen_dirty", False) or request.method not in ("GET", "HEAD") or response.status_code >= 500:
        return response
    session_ = db.session
    if session_.new or session_.dirty or session_.deleted:
        return response                                   # (never save something the page changed but didn't save)
    try:
        session_.commit()
    except Exception:  # noqa: BLE001
        session_.rollback()
    return response


def keepalive():
    """POST /keepalive: the page calls this now and then while you type or scroll; the request itself (through
    guard above) resets the idle clock."""
    return ("", 204) if _who() else ("Not signed in", 401)


def idle_watch():
    """For the page's own idle timer (layout.html, personal/_base.html), or None when nobody is signed in here."""
    who = _who()
    if who is None or request.endpoint in LOGIN_ENDPOINTS:
        return None
    return {"seconds": IDLE_TIMEOUT, "keepalive": url_for("keepalive"), "login": login_url(who, timeout=1)}


def init_app(app):
    app.before_request(guard)
    app.after_request(save_seen)
    app.after_request(keep_password_mark)
    app.add_url_rule("/keepalive", "keepalive", keepalive, methods=["POST"])
    app.context_processor(lambda: {"idle_watch": idle_watch() if has_request_context() else None})
