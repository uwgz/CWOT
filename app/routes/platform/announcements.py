"""Platform → Announcements: what CountWell One tells the people of every business, between the two sign-in steps
(app/models/announcement.py)."""
from datetime import date

from flask import flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Announcement
from app.models.announcement import KINDS
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required


@bp.route("/announcements")
@platform_required
def announcements():
    rows = Announcement.query.order_by(Announcement.starts_on.desc(), Announcement.id.desc()).all()
    return render_template("platform/announcements.html", page="announcements", rows=rows, kinds=KINDS,
                           today=date.today(), **_shared())


@bp.route("/announcements", methods=["POST"])
@platform_required
def announcement_save():
    """Add one, change one (id in the form) or remove one (action=delete)."""
    raw = request.form.get("id") or ""
    row = db.session.get(Announcement, int(raw)) if raw.isdigit() else None
    if request.form.get("action") in ("stop", "show") and row is not None:
        from app.models.mixins import utcnow
        row.stopped_at = utcnow() if request.form["action"] == "stop" else None
        db.session.commit()
        flash("Stopped: nobody sees it any more." if row.stopped_at else "Showing again.", "success")
        return redirect(url_for("platform.announcements"))
    if request.form.get("action") == "delete":
        if row is not None:
            db.session.delete(row)
            db.session.commit()
            flash("Announcement removed.", "success")
        return redirect(url_for("platform.announcements"))
    title = " ".join((request.form.get("title") or "").split())[:100]
    body = " ".join((request.form.get("body") or "").split())[:600]
    title_fr = " ".join((request.form.get("title_fr") or "").split())[:100]
    body_fr = " ".join((request.form.get("body_fr") or "").split())[:600]
    if not title or not title_fr:
        flash("Give the announcement a title in English and in French.", "error")
        return redirect(url_for("platform.announcements"))
    if bool(body) != bool(body_fr):
        flash("Write the text in both languages (or in neither).", "error")
        return redirect(url_for("platform.announcements"))
    if row is None:
        row = Announcement(starts_on=date.today())
        db.session.add(row)
    row.kind = request.form.get("kind") if request.form.get("kind") in KINDS else "news"
    row.title, row.body = title, body
    row.title_fr, row.body_fr = title_fr, body_fr or None
    db.session.commit()
    flash("Announcement saved. People see it after typing their business username, until you stop it."
          if row.showing() else "Announcement saved. It is stopped: Show it again when you want.", "success")
    return redirect(url_for("platform.announcements"))
