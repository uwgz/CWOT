"""Working offline: one person at a time takes the business offline in the desktop app (an administrator, or a
manager allowed on the Employees page, when the platform enabled the mode). While active:

  * nobody changes business records, the offline person included (their work is sent back when they return);
  * personal things still work: messages, notifications, clock in/out, profile, language, Documents;
  * an administrator can end it (Settings → Working offline): the offline work is thrown away.

Coming back, the app checks the session is still active, sends its work through the website's forms, and finishes.
check() refuses other changes with a message (or JSON 423)."""
import secrets

from flask import g, jsonify, redirect, request
from flask_login import current_user

# The offline person's own changes, sent back when they return: X-CW-Offline: <session code>
SYNC_HEADER = "X-CW-Offline"

# Personal things anyone may still do (blueprints of the business side, and a few endpoints)
OPEN_BLUEPRINTS = {"messages", "notifications", "documents", "auth", "media", "pwa", "i18n"}
OPEN_ENDPOINTS = {"reports.punch_clock", "reports.punch_range", "settings.offline_end", "set_language", "i18n.set_language",
                  "dashboard.set_range"}        # (the Dashboard's date range: how it is viewed)
# The desktop app's own JSON routes (app/routes/api): /web/… is checked again inside, as the website's own route
API_OPEN = ("/api/v1/auth/", "/api/v1/keepalive", "/api/v1/account/", "/api/v1/messages", "/api/v1/notifications",
            "/api/v1/punch", "/api/v1/offline/", "/api/v1/web/")


def active_session(business_id):
    """The business's active OfflineSession, or None (looked up once per request)."""
    from app.models import OfflineSession

    business_id = _company_id(business_id)        # one person offline for the whole business, all branches included
    cache = g.setdefault("_offline_sessions", {})
    if business_id not in cache:
        cache[business_id] = (OfflineSession.query.filter_by(business_id=business_id, status="active").first()
                              if business_id else None)
    return cache[business_id]


def _company_id(business_id):
    from app.extensions import db
    from app.models import Business

    found = db.session.get(Business, business_id) if business_id else None
    return found.parent_id if found is not None and found.parent_id else business_id


def forget():
    """After starting or ending a session in this request."""
    g.pop("_offline_sessions", None)


def offline_on(business):
    """The platform allows it (online and offline) and the business's administrator turned it on (for every branch)."""
    business = getattr(business, "company", business)
    return bool(business and business.offline_mode and business.offline_enabled)


def may_go_offline(user):
    """Only when offline_on(): administrators, and the managers and staff an administrator allows."""
    business = getattr(user, "business", None)
    if not offline_on(business) or getattr(user, "kind", "") != "business":
        return False
    return user.role == "admin" or (user.role in ("manager", "staff") and bool(user.can_work_offline))


def people(business_id):
    """Everyone an administrator can allow to work offline (managers and staff still working), with their employee."""
    from app.models import Employee, User
    from app.utils.tenant import for_business

    out = []
    for u in for_business(User, business_id):
        if u.role in ("manager", "staff") and u.is_active_account:
            emp = for_business(Employee, business_id).filter(Employee.user_id == u.id).first()
            if emp is not None and emp.status != "left":
                out.append((u, emp))
    return sorted(out, key=lambda x: (x[0].role != "manager", x[0].full_name.lower()))


def new_code():
    return secrets.token_urlsafe(12)[:16]


def message(session_, user=None):
    """What everyone else is told."""
    from app.utils.i18n import translate
    from app.utils.timezones import local_now

    who = session_.user_name
    when = ""
    if session_.started_at:
        try:
            when = local_now(user or current_user, session_.started_at).strftime("%b %d, %H:%M")
        except Exception:  # noqa: BLE001
            when = ""
    if user is not None and session_.user_id == getattr(user, "id", None):
        return translate("You are working offline (since {when}). Changes are made in the desktop app and sent when you "
                         "come back online.", when=when)
    return translate("{name} is working offline since {when}. Nothing can be changed until they are back online. You can "
                     "still view everything, send messages and clock in.", name=who, when=when)


def lock_info(user):
    """For pages and the app: None, or {"by", "since", "mine", "message"}."""
    business_id = getattr(user, "business_id", None)
    s = active_session(business_id) if business_id else None
    if s is None:
        return None
    from app.models.mixins import as_utc

    return {"by": s.user_name, "since": as_utc(s.started_at).isoformat() if s.started_at else None,
            "since_at": s.started_at, "mine": s.user_id == user.id, "message": message(s, user)}


def _is_open():
    if request.blueprint == "api":
        return request.path.startswith(API_OPEN)
    if request.endpoint in OPEN_ENDPOINTS:
        return True
    return (request.blueprint or "").split(".")[0] in OPEN_BLUEPRINTS


def check():
    """Before every request: refuse a change to the business while someone works offline."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    try:
        signed_in = current_user.is_authenticated
    except Exception:  # noqa: BLE001 - no user loaded (static files …)
        return None
    if not signed_in or getattr(current_user, "kind", "") != "business":
        return None
    s = active_session(current_user.business_id)
    if s is None or _is_open():
        return None
    # the offline person sending back what they did offline
    if s.user_id == current_user.id and request.headers.get(SYNC_HEADER) == s.code:
        return None
    text = message(s, current_user)
    wants_json = (request.blueprint == "api" or request.headers.get("X-Requested-With") == "fetch"
                  or request.accept_mimetypes.best == "application/json")
    if wants_json:
        info = dict(lock_info(current_user) or {})
        info.pop("since_at", None)
        res = jsonify(error="offline_lock", message=text, ok=False, offline=info)
        res.status_code = 423
        return res
    from flask import flash

    flash(text, "error")
    back = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else None
    if not back:                                          # the page of that part of the business (POST-only addresses)
        from flask import url_for
        try:
            back = url_for(f"{request.blueprint}.index")
        except Exception:  # noqa: BLE001
            back = url_for("home")
    return redirect(back)


def init_app(app):
    app.before_request(check)

    @app.context_processor
    def _offline_lock():
        try:
            if current_user.is_authenticated and getattr(current_user, "kind", "") == "business":
                return {"offline_lock": lock_info(current_user)}
        except Exception:  # noqa: BLE001
            pass
        return {"offline_lock": None}


# ---------------------------------------------------------------- starting and ending a session

class OfflineError(ValueError):
    pass


def start(user, device=""):
    """Take the business offline for this person. Returns the session. The caller commits."""
    from app.extensions import db
    from app.models import OfflineSession
    from app.utils.audit import audit

    if not may_go_offline(user):
        raise OfflineError("You can't work offline in this business. An administrator can allow it in Settings → Working offline.")
    s = active_session(user.business_id)
    if s is not None:
        if s.user_id == user.id:
            return s                                       # already theirs (the app asked twice)
        raise OfflineError(f"{s.user_name} is already working offline. Only one person at a time can.")
    s = OfflineSession(code=new_code(), business_id=_company_id(user.business_id), user_id=user.id,
                       user_name=user.full_name)
    db.session.add(s)
    db.session.flush()
    audit("offline_started", f"{user.full_name}{(' · ' + device) if device else ''}")
    _tell_others(user, s, started=True)
    forget()
    return s


def finish(user, code, sent=0):
    """They are back online and what they did offline was sent: the business is open again. The caller commits."""
    from app.models import OfflineSession
    from app.models.mixins import utcnow
    from app.utils.audit import audit

    s = OfflineSession.query.filter_by(code=code, business_id=_company_id(user.business_id)).first()
    if s is None or s.user_id != user.id:
        raise OfflineError("This offline session isn't yours.")
    if s.status == "discarded":
        raise OfflineError("An administrator ended your offline session: what you recorded offline was not kept.")
    if s.status == "active":
        s.status, s.ended_at, s.sent = "synced", utcnow(), int(sent or 0)
        audit("offline_synced", f"{s.user_name}: {s.sent} records sent")
        _tell_others(user, s, started=False)
        forget()
    return s


def discard(admin, s):
    """An administrator ends someone's session (lost computer …): what they recorded offline is thrown away when
    their computer connects again. The caller commits."""
    from app.models.mixins import utcnow
    from app.routes.business.notifications.services import notify
    from app.models import User
    from app.extensions import db
    from app.utils.audit import audit

    if s.status != "active":
        raise OfflineError("This offline session has already ended.")
    s.status, s.ended_at, s.ended_by_name = "discarded", utcnow(), admin.full_name
    audit("offline_discarded", f"{s.user_name}'s offline session ended by {admin.full_name}")
    person = db.session.get(User, s.user_id) if s.user_id else None
    if person is not None and person.id != admin.id:
        notify(person.business_id, [person], kind="account", key=f"offline-discarded:{s.code}",
               title="Your offline session was ended",
               body=f"{admin.full_name} ended it. What you recorded offline will not be sent; when your computer "
                    "is online again, the desktop app shows the business as it is now.")
    forget()


def _tell_others(user, s, started):
    """A notification to everyone else in the business: they can only view, or they can change things again."""
    from app.models import User
    from app.routes.business.notifications.services import notify
    from app.utils.tenant import for_business

    from app.utils.branch_access import family_ids

    for business_id in family_ids(user.business):            # everyone in every branch: they all wait
        others = [u for u in for_business(User, business_id) if u.id != user.id and u.is_active_account]
        if started:
            notify(business_id, others, kind="account", key=f"offline-started:{s.code}",
                   title=f"{user.full_name} is working offline",
                   body="Until they are back online you can view everything, send messages and clock in, but not change "
                        "the business's records.")
        else:
            notify(business_id, others, kind="account", key=f"offline-ended:{s.code}",
                   title=f"{user.full_name} is back online",
                   body="What they recorded offline has been sent. You can change things again.")
