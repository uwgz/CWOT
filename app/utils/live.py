"""Live pages: every saved change to a business's data moves its "last change" stamp (businesses.changed_ms); open
pages poll it (GET /<biz>/notifications/changed) and reload, or say "Something changed" while someone is typing.
Only page content moves it: not the activity log, notifications, seen marks, messages or sign-in bookkeeping."""
import logging
import time

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

QUIET = {"AuditLog", "Notification", "PersonalNotification", "SeenMark", "MessageRead", "Message", "TxnCounter",
         # sign-in bookkeeping, not page content
         "ApiToken", "DownloadCode", "PlatformNotification"}
# a user's columns that change by themselves (signing in, the idle clock): not a change on any page
QUIET_USER = {"last_login_at", "last_seen_at", "last_device", "failed_logins", "locked_until", "session_key", "idle_out",
              "password_hash", "must_change_password", "updated_at"}
KEY = "cw_live_changed"
QUIET_KEY = "cw_live_quiet"


class quietly:
    """`with live.quietly():` what is saved inside is setup the app does by itself (the suggested work reports, the
    stock's first location), not someone's change: open pages don't say "Something changed" for it. What was
    waiting to be saved before is saved (and counted) first, so a real change is never hidden."""

    def __enter__(self):
        from app.extensions import db

        db.session.flush()
        db.session.info[QUIET_KEY] = db.session.info.get(QUIET_KEY, 0) + 1
        return self

    def __exit__(self, *exc):
        from app.extensions import db

        try:
            if exc[0] is None:
                db.session.flush()
        finally:
            db.session.info[QUIET_KEY] = db.session.info.get(QUIET_KEY, 1) - 1
        return False


def _business_of(obj, deleted=False):
    cls = type(obj).__name__
    if cls in QUIET:
        return None
    business_id = getattr(obj, "business_id", None) if hasattr(type(obj), "business_id") else None
    if not isinstance(business_id, int):
        return None
    if cls == "User" and not deleted:
        state = inspect(obj)
        if state.persistent and not any(attr.history.has_changes() for attr in state.attrs if attr.key not in QUIET_USER):
            return None
    return business_id


def _after_flush(session, _context):
    if session.info.get(QUIET_KEY):
        return
    try:
        found = session.info.setdefault(KEY, set())
        for obj in session.new:
            found.add(_business_of(obj))
        for obj in session.dirty:
            if session.is_modified(obj, include_collections=False):
                found.add(_business_of(obj))
        for obj in session.deleted:
            found.add(_business_of(obj, deleted=True))
        found.discard(None)
    except Exception:  # noqa: BLE001 — never stop a save because of this
        log.exception("Could not note what changed")


def _after_commit(session):
    ids = session.info.pop(KEY, None)
    if not ids:
        return
    try:
        from app.extensions import db
        from app.models import Business

        table = Business.__table__
        with db.engine.begin() as conn:   # its own short transaction: the session's is over
            conn.execute(table.update().where(table.c.id.in_(ids))
                         .values(changed_ms=int(time.time() * 1000), updated_at=table.c.updated_at))
    except Exception:  # noqa: BLE001
        log.exception("Could not move the live stamp")


def _after_rollback(session):
    session.info.pop(KEY, None)


def watch():
    """For layout.html: where to ask and the stamp the page was made at, for a signed-in business user; else None."""
    from flask import has_request_context, request, url_for
    from flask_login import current_user

    from app.utils.session_guard import NOT_A_PAGE, _who

    if not has_request_context() or request.endpoint in NOT_A_PAGE or _who() != "business":
        return None
    if request.endpoint == "audit_jobs.view":          # the auditor typing an audit: their page saves by itself
        return None
    try:
        business = current_user.business
        return {"url": url_for("notifications.changed"), "v": getattr(business, "changed_ms", None) or 0}
    except Exception:  # noqa: BLE001 — e.g. the column isn't there yet
        return None


def init_app(app):
    app.context_processor(lambda: {"live_watch": watch()})
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)
        event.listen(Session, "after_commit", _after_commit)
        event.listen(Session, "after_rollback", _after_rollback)


def stamp(business_id):
    from app.extensions import db
    from app.models import Business

    return db.session.query(Business.changed_ms).filter(Business.id == business_id).scalar() or 0


JOINED_WINDOW = 120             # seconds: a clock-in this recent is announced ("Patrick Uwigize, Joined")


def joined(user, since):
    """Who clocked in since the clock-in numbered `since` (the newest one the open page knows), for the "Joined"
    notice with a sound. The first look (since missing) only learns the newest number. Not your own; not for
    auditors (they are outside the team)."""
    from datetime import datetime, timedelta, timezone

    from app.extensions import db
    from app.models import Attendance

    last = db.session.query(db.func.max(Attendance.id)).filter(Attendance.business_id == user.business_id).scalar() or 0
    if since is None or since >= last or getattr(user, "is_auditor", False):
        return {"last": last, "joined": []}
    recent = datetime.now(timezone.utc) - timedelta(seconds=JOINED_WINDOW)
    rows = (Attendance.query.filter(Attendance.business_id == user.business_id, Attendance.id > since,
                                    Attendance.clock_in >= recent, Attendance.user_id != user.id)
            .order_by(Attendance.id).limit(5).all())
    return {"last": last, "joined": [{"id": a.id, "name": a.user.full_name if a.user else a.user_name} for a in rows]}
