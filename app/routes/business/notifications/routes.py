"""Notifications page (the bell in the top bar)."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Notification, Role
from app.models.mixins import utcnow
from app.routes.business.notifications import bp
from app.routes.business.notifications.services import delete_notifications, mark_all_read, sync_alerts
from app.utils.permissions import require_role
from app.utils.tenant import scoped
from app.utils.security import current_link
from app.utils.workspace import workspace_link
from config import BUSINESS_PREFIX


@bp.route("/")
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def index():
    sync_alerts(current_user.business_id)
    db.session.commit()
    items = scoped(Notification).filter_by(user_id=current_user.id, deleted_at=None).order_by(Notification.id.desc()).limit(100).all()
    return render_template("business/notifications/index.html", page_title="Notifications", page_detail="Alerts for you",
                           new_items=[n for n in items if n.read_at is None],
                           old_items=[n for n in items if n.read_at is not None])


@bp.route("/changed")
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def changed():
    """The business's "last change" stamp: open pages ask every few seconds and load again when it moved
    (app/utils/live.py). Not activity: it doesn't keep anyone signed in."""
    from flask import jsonify

    from app.utils.live import joined, stamp

    response = jsonify(v=stamp(current_user.business_id), **joined(current_user, request.args.get("joined", type=int)))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/<int:note_id>")
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def open_notification(note_id):
    note = scoped(Notification).filter_by(id=note_id, user_id=current_user.id, deleted_at=None).first_or_404()
    if note.read_at is None:
        note.read_at = utcnow()
        db.session.commit()
    return redirect(workspace_link(current_link(note.link, BUSINESS_PREFIX)) or url_for("notifications.index"))


@bp.route("/read-all", methods=["POST"])
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def read_all():
    mark_all_read(current_user)
    db.session.commit()
    flash("All notifications marked as read", "success")
    return redirect(url_for("notifications.index"))


@bp.route("/<int:note_id>/delete", methods=["POST"])
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def delete(note_id):
    if not delete_notifications(current_user, note_id):
        abort(404)
    db.session.commit()
    flash("Notification deleted", "success")
    return redirect(url_for("notifications.index"))


@bp.route("/delete-read", methods=["POST"])
@require_role(Role.AUDITOR)       # everyone of the business, auditors too
def delete_read():
    n = delete_notifications(current_user)
    db.session.commit()
    flash(f"{n} read notification{'' if n == 1 else 's'} deleted", "success")
    return redirect(url_for("notifications.index"))
