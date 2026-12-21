"""Notifications page, the bell's live updates (poll), and opening one. They are also kept fresh while the
person clicks around (keep_fresh / sync_after_change), so nobody has to open the page to be told."""
import time

from flask import abort, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from werkzeug.routing import BuildError

from app.routes.personal.notifications import bp
from app.routes.personal.notifications import services as notify
from app.utils.permissions import is_personal_user, personal_login_required
from app.utils.ui import time_ago

SYNC_SECONDS = 120  # how often the checks run while the user clicks around (the Notifications page always runs them)
# Requests that are not a page being opened: no need to look for new notifications there

NOT_PAGES = {None, "static", "personal.settings.photo", "personal.properties.view_document", "keepalive",
             "personal.auth.logout", "personal.notifications.index", "personal.notifications.poll"}


@bp.before_app_request
def keep_fresh():
    if not is_personal_user() or request.endpoint == "keepalive":
        return
    if request.method != "GET":
        return  # handled by sync_after_change below
    if request.endpoint in NOT_PAGES or request.accept_mimetypes.best != "text/html":
        return
    now = time.time()
    if now - session.get("notif_sync", 0) >= SYNC_SECONDS:
        session["notif_sync"] = now
        notify.refresh(current_user)

@bp.app_context_processor
def badge():
    """notif_unread is what the bell in the top bar shows, on every private page."""
    if not is_personal_user():
        return {}
    return {"notif_unread": notify.unread_count(current_user),
        "notif_latest": notify.latest_id(current_user)}


def _row(n):
    return dict(id=n.id, kind=n.kind, level=n.level, title=n.title, body=n.body, ago=time_ago(n.created_at),
                unread=n.read_at is None, emailed=n.emailed_at is not None,
                href=url_for("personal.notifications.open_notification", nid=n.id) if n.endpoint else None)


def _back():
    """Back to the list the user was looking at (All or Unread)."""
    return redirect(url_for("personal.notifications.index", show="unread" if request.form.get("show") == "unread" else None))


@bp.route("")
@personal_login_required
def index():
    notify.refresh(current_user)
    session["notif_sync"] = time.time()
    show = "unread" if request.args.get("show") == "unread" else "all"
    rows, total = notify.feed(current_user, unread_only=show == "unread")
    return render_template("personal/notifications/index.html", rows=[_row(n) for n in rows], total=total, show=show,
                           unread=notify.unread_count(current_user))

@bp.route("/poll")
@personal_login_required
def poll():
    now = time.time()
    if now - session.get("notif_sync", 0) >= SYNC_SECONDS:  # time-based events (loan due...) still get picked up
        session["notif_sync"] = now
        notify.refresh(current_user)
    after = request.args.get("after", 0, type=int)
    new = notify.newer_than(current_user, after)
    return jsonify(unread=notify.unread_count(current_user),
                   latest=notify.latest_id(current_user),
                   new=[_row(n) for n in new])


@bp.route("/<int:nid>/open")
@personal_login_required
def open_notification(nid):
    """Mark it read and continue to the page it is about."""
    n = notify.get(current_user, nid)
    if n is None:
        abort(404)
    endpoint = n.endpoint
    notify.set_read(current_user, nid, True)
    try:
        return redirect(url_for(endpoint) if endpoint else url_for("personal.notifications.index"))
    except BuildError:  # the page was renamed since this was written
        return redirect(url_for("personal.notifications.index"))


@bp.route("/<int:nid>/<action>", methods=["POST"])
@personal_login_required
def act(nid, action):
    """Mark read, mark unread or delete one notification."""
    if action == "read":
        notify.set_read(current_user, nid, True)
    elif action == "unread":
        notify.set_read(current_user, nid, False)
    elif action == "delete":
        notify.dismiss(current_user, nid)
    else:
        abort(404)
    return _back()


@bp.route("/read-all", methods=["POST"])
@personal_login_required
def read_all():
    notify.mark_all_read(current_user)
    return _back()


@bp.route("/clear", methods=["POST"])
@personal_login_required
def clear():
    notify.dismiss_all(current_user)
    return _back()


@bp.after_app_request
def sync_after_change(resp):
    """After a successful change (new transaction, loan...) look for notifications right away."""
    ep = request.endpoint or ""
    if (request.method == "POST" and resp.status_code < 400 and is_personal_user() and ep.startswith("personal.")
            and not ep.startswith(("personal.notifications.", "personal.auth."))):
        session["notif_sync"] = time.time()
        notify.refresh(current_user)
    return resp