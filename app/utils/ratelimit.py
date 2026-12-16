"""Per-visitor limits (on top of per-account locks): stop one computer trying many accounts, asking for many emails,
or flooding public forms ("Too many tries", 429). Kept in rate_hits with hashed addresses; if the database hiccups,
nobody is blocked."""
import hashlib
import hmac
import time

from flask import abort, current_app, request

# kind: (how many, in how many seconds)
LIMITS = {
    "signin": (30, 600),     # business / username / password steps, personal and platform sign-in
    "code": (30, 600),       # the 6-digit codes: typing them and "send a new code"
    "reset": (20, 3600),     # forgotten passwords (all three), reset links and the platform security questions
    "public": (120, 600),    # public forms: surveys filled by people with the link
    "report": (60, 600),     # browser reports of blocked content (Content-Security-Policy)
    "ai_refresh": (6, 3600), # AI suggests: "Refresh" (per account)
    "ai_words": (12, 86400), # AI suggests: questions to Gemini (per account, a day; past it: built-in sentences)
    "human": (40, 600),      # "I am not a bot" checks asked for and answered (app/utils/human_check.py)
    "contact": (5, 3600),    # messages sent from the Contact page
    "human_once": (1, 604800),   # each check works once (counted by its own random number, not by visitor)
    "chat": (60, 600),       # questions to the chat assistant on the public pages
    "chat_mail": (6, 3600),  # questions it passes on to the platform's administrator by email
    "chat_ai": (20, 3600),   # questions it answers with the AI (app/flora_ai.py): one visitor can't use the free limit
    # not per page but per account and address (CountWell Personal sign-in: 5 wrong passwords pause that pair)
    "password": (5, 300),
}


def visitor():
    """The visitor's address, hashed. (In production ProxyFix puts the real address in remote_addr.)"""
    return hashed(request.remote_addr or "?")


def _insert(dialect):
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert


def _key(kind, who=None):
    return f"{kind}:{who or visitor()}"


def hit(kind, now=None, who=None):
    """Count one try of this kind for this visitor (or for `who`, an already hashed key). Returns how many so far
    in this period (0 = couldn't count). Saved at once, so it counts even if the page fails afterwards."""
    from app.extensions import db
    from app.models import RateHit

    _, seconds = LIMITS[kind]
    window = int((now if now is not None else time.time()) // seconds)
    table = RateHit.__table__
    try:
        insert = _insert(db.engine.dialect.name)
        key = _key(kind, who)
        db.session.execute(insert(table).values(key=key, slot=window, count=1)
                           .on_conflict_do_update(index_elements=["key", "slot"], set_={"count": table.c["count"] + 1}))
        count = db.session.execute(db.select(table.c["count"]).where(table.c["key"] == key, table.c["slot"] == window)).scalar()
        db.session.commit()
        return count or 0
    except Exception:  # noqa: BLE001 — never block people because the counter can't be reached
        db.session.rollback()
        current_app.logger.warning("rate limit %s could not be counted", kind, exc_info=True)
        return 0


def peek(kind, now=None, who=None):
    """How many tries of this kind so far in this period, without counting one."""
    from app.extensions import db
    from app.models import RateHit

    _, seconds = LIMITS[kind]
    window = int((now if now is not None else time.time()) // seconds)
    table = RateHit.__table__
    try:
        return db.session.execute(db.select(table.c["count"]).where(table.c["key"] == _key(kind, who),
                                                                    table.c["slot"] == window)).scalar() or 0
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return 0


def forget(kind, now=None, who=None):
    """Start counting again (e.g. after the right password)."""
    from app.extensions import db
    from app.models import RateHit

    _, seconds = LIMITS[kind]
    window = int((now if now is not None else time.time()) // seconds)
    try:
        RateHit.query.filter_by(key=_key(kind, who), slot=window).delete(synchronize_session=False)
    except Exception:  # noqa: BLE001
        db.session.rollback()


def hashed(*parts):
    """A key for `who`: the parts (an address, an email …) hashed with SECRET_KEY."""
    key = (current_app.config.get("SECRET_KEY", "") or "").encode()
    return hmac.new(key, "\x1f".join(str(p) for p in parts).encode(), hashlib.sha256).hexdigest()[:24]


def check(kind, now=None):
    """Count this try; past the limit, stop here with "Too many tries" (429)."""
    if not current_app.config.get("RATE_LIMITS", True):
        return
    if hit(kind, now) > LIMITS[kind][0]:
        current_app.logger.warning("rate limit reached: %s from %s", kind, visitor())
        abort(429)


def forget_old(now=None):
    """Remove counts older than a day (the daily job calls this)."""
    from app.models import RateHit

    now = now if now is not None else time.time()
    removed = 0
    for kind, (_, seconds) in LIMITS.items():
        removed += (RateHit.query.filter(RateHit.key.like(f"{kind}:%"), RateHit.slot < int((now - 86400) // seconds))
                    .delete(synchronize_session=False))
    return removed


# Which pages count against which limit (only when a form is sent: opening the page is free)
ENDPOINTS = {
    # sign in: the business, then username and password; personal and platform sign-in
    "auth.login": "signin", "workspace_login": "signin", "personal.auth.login": "signin", "platform.login": "signin",
    "api.business": "signin", "api.password": "signin", "api.code": "code", "api.resend": "code",
    # the 6-digit codes
    "workspace_code": "code", "workspace_code_resend": "code", "personal_code": "code",
    "personal_code_resend": "code", "platform.code": "code", "platform.resend_code": "code",
    # forgotten passwords, reset links and the platform security questions
    "workspace_forgot": "reset", "workspace_reset": "reset", "personal.auth.forgot_password": "reset",
    "personal.auth.reset_password": "reset", "platform.forgot_password": "reset", "platform.reset_password": "reset",
    "platform.recover": "reset", "platform.recover_step": "reset",
    # public forms (people with a survey link)
    "survey_public.fill": "public",
    # Content-Security-Policy reports sent by browsers
    "csp_report": "report",
}


def init_app(app):
    @app.before_request
    def _limits():
        if request.method == "POST":
            kind = ENDPOINTS.get(request.endpoint or "")
            if kind:
                check(kind)
