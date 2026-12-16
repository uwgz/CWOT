"""Trackers in Reports (/<business>/reports/trackers/<code>): hand-entered tables (app/utils/tracker_table.py,
public/static/js/tracker.js). Managers and up."""
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import BusinessTracker as Tracker, Role
from app.routes.business.reports import bp
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import scoped
from app.utils.tracker_table import (LIMITS, MAX_TRACKERS, TrackerError, blank, card, clean, clean_title,
                                     new_code)

ROLE = Role.MANAGER


def trackers_of_business():
    return [card(t.code, t.title, t.data) for t in scoped(Tracker).order_by(Tracker.updated_at.desc()).all()]


def _tracker_or_404(code):
    tracker = scoped(Tracker).filter(Tracker.code == (code or "").lower()).first()
    if tracker is None:
        abort(404)
    return tracker


@bp.route("/trackers/")
@require_role(ROLE)
def trackers():
    """The Trackers tab of Reports: every tracker of the business, and a new one."""
    return render_template("business/reports/trackers.html", page_title="Trackers", page_detail="Tables you fill in by hand",
                           trackers=trackers_of_business())


@bp.route("/trackers/new", methods=["POST"])
@require_role(ROLE)
def new_tracker():
    try:
        title = clean_title(request.form.get("title"))
        if scoped(Tracker).count() >= MAX_TRACKERS:
            raise TrackerError(f"A business can have at most {MAX_TRACKERS} trackers.")
    except TrackerError as e:
        flash(str(e), "error")
        return redirect(url_for("reports.trackers"))
    code = new_code()
    while Tracker.query.filter_by(code=code).first():
        code = new_code()
    tracker = Tracker(business_id=current_user.business_id, code=code, title=title, data=blank(),
                      created_by_name=current_user.full_name)
    db.session.add(tracker)
    audit("tracker.create", f"Tracker {title}")
    db.session.commit()
    return redirect(url_for("reports.tracker", code=tracker.code))


@bp.route("/trackers/<code>")
@require_role(ROLE)
def tracker(code):
    t = _tracker_or_404(code)
    return render_template("business/reports/tracker.html", page_title=t.title, page_detail="Tracker · entered by hand",
                           tracker=t, data=t.data, limits=LIMITS, currency=current_user.business.currency)


@bp.route("/trackers/<code>/save", methods=["POST"])
@require_role(ROLE)
def save_tracker(code):
    """Saves the whole table (JSON); the page calls this as you type."""
    t = _tracker_or_404(code)
    body = request.get_json(silent=True) or {}
    try:
        t.data = clean(body.get("data"))             # a new dict, so the JSON column is saved
        title = body.get("title")
        if title is not None and " ".join(str(title).split()):
            t.title = clean_title(title)
    except TrackerError as e:
        db.session.rollback()
        return jsonify(ok=False, error=str(e)), 422
    db.session.commit()
    return jsonify(ok=True, title=t.title)


@bp.route("/trackers/<code>/delete", methods=["POST"])
@require_role(ROLE)
def delete_tracker(code):
    t = _tracker_or_404(code)
    audit("tracker.delete", f"Tracker {t.title}")
    db.session.delete(t)
    db.session.commit()
    flash(f"Tracker {t.title} deleted.", "success")
    return redirect(url_for("reports.trackers"))
