"""Work reports (/<business>/work-reports/): employees send their daily and weekly reports; administrators make the
reports in steps (pop-ups: name and days, who fills it, questions) and read what is sent."""
from io import BytesIO

from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Role, User, WorkReport, WorkReportFile, WorkReportForm
from app.models.business.work_report import FREQUENCIES, WEEKDAYS
from app.routes.business.surveys.services import MAX_QUESTIONS
from app.routes.business.workreports import bp
from app.routes.business.workreports import services as svc
from app.routes.business.workreports.services import (ACCEPT, KINDS, MAX_BYTES, MAX_FILES, ReportError,
                                                      can_change, can_read, ensure_defaults, fills_reports,
                                                      forms_for, overview, save_report, status)
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import scoped

ADMIN = Role.ADMIN


def _form(code):
    return scoped(WorkReportForm).filter(WorkReportForm.code == (code or "").lower()).first_or_404()


def _report(code):
    report = scoped(WorkReport).filter(WorkReport.code == (code or "").lower()).first_or_404()
    if not can_read(report, current_user):
        abort(404)
    return report


@bp.route("/")
@require_role(Role.VIEW_ONLY)
def index():
    try:
        if ensure_defaults(current_user.business):
            db.session.commit()
    except IntegrityError:                  # another page made them a moment ago
        db.session.rollback()
    if current_user.has_role(ADMIN):
        return _admin_index()
    mine = [status(f, current_user) for f in forms_for(current_user)]
    history = (scoped(WorkReport).filter(WorkReport.user_id == current_user.id)
               .order_by(WorkReport.sent_at.desc()).limit(40).all())
    return render_template("business/workreports/mine.html", page_title="Work reports",
                           page_detail=f"{sum(1 for m in mine if m['due'] and not m['report'])} to send",
                           mine=mine, history=history, can_change=can_change)


def form_json(f):
    """What a report's step pop-ups are filled with."""
    return {"code": f.code, "title": f.title, "frequency": f.frequency, "days": list(f.days or []),
            "everyone": bool(f.everyone), "people": [p.id for p in f.people], "questions": f.questions or [],
            "draft": bool(f.draft), "steps": svc.steps(f), "sent": bool(f.reports),
            "actions": {k: url_for("workreports.step", code=f.code, step=k) for k, _ in svc.STEPS}}


def _admin_index(reopen=None, status_code=200):
    """Not finished (drafts: their steps, Continue) at the top, then who sent the reports that are on, then the
    paused ones. ?next=<code> opens a draft's next step, ?edit=<code>&step=… one step; reopen: a step to fix."""
    form_code, person = request.args.get("form", ""), request.args.get("person", type=int)
    forms = scoped(WorkReportForm).order_by(WorkReportForm.id).all()
    query = scoped(WorkReport)
    chosen = next((f for f in forms if f.code == form_code), None)
    if chosen:
        query = query.filter(WorkReport.form_id == chosen.id)
    if person:
        query = query.filter(WorkReport.user_id == person)
    reports = query.order_by(WorkReport.sent_at.desc()).limit(60).all()
    people = {r.user_id: r.user_name for r in scoped(WorkReport).with_entities(WorkReport.user_id, WorkReport.user_name).distinct()}
    status_rows = overview(current_user.business_id)
    if reopen is None:
        code = request.args.get("next") or request.args.get("edit")
        f = next((x for x in forms if x.code == code), None)
        if f is not None:
            nxt = svc.next_step(f) if request.args.get("next") else None
            key = nxt["key"] if nxt else request.args.get("step")
            if key in dict(svc.STEPS):
                reopen = {"step": key, "form": form_json(f), "error": ""}
    staff = [u for u in scoped(User).filter(User.is_active_account.is_(True)).order_by(User.full_name) if fills_reports(u)]
    return render_template("business/workreports/admin.html", page_title="Work reports",
                           page_detail=" · ".join(f"{o['form'].title}: {o['sent']}/{o['expected']}" for o in status_rows),
                           forms=forms, overview=status_rows, reports=reports, chosen=chosen, person=person,
                           people=sorted(people.items(), key=lambda p: (p[1] or "").lower()),
                           drafts=[f for f in forms if f.draft], paused=[f for f in forms if not f.draft and not f.is_active],
                           form_json=form_json, next_step=svc.next_step, reopen=reopen,
                           error=(reopen or {}).get("error") or None,          # (for the desktop app: bridge.py)
                           staff=staff, weekdays=WEEKDAYS, frequencies=FREQUENCIES, kinds=KINDS,
                           max_questions=MAX_QUESTIONS), status_code


# ------------------------------------------------------------------ filling one in (everyone except administrators)

@bp.route("/<code>", methods=["GET", "POST"])
@require_role(Role.VIEW_ONLY)
def fill(code):
    form = _form(code)
    if current_user.has_role(ADMIN):                 # administrators don't fill reports: its questions instead
        return redirect(url_for("workreports.index", edit=form.code, step="questions"))
    if form not in forms_for(current_user):
        flash("This report isn't one you fill.", "info")
        return redirect(url_for("workreports.index"))
    state = status(form, current_user)
    report, errors, values = state["report"], {}, {}
    if request.method == "POST":
        try:
            saved, errors = save_report(form, current_user, request.form, request.files.getlist("files"))
        except ReportError as e:
            saved, errors = None, {"_": str(e)}
        if saved is not None:
            audit("work_report.send", f"{form.title} {saved.period}")
            db.session.commit()
            flash("Report sent. Thank you!" if report is None else "Report updated.", "success")
            return redirect(url_for("workreports.index"))
        db.session.rollback()
        values = request.form
    elif report is not None:
        values = _values(form, report.answers)
    return render_template("business/workreports/fill.html", page_title=form.title, page_detail=_period_text(form, state),
                           form=form, state=state, report=report, errors=errors, values=values,
                           picked=_picked(form, values), accept=ACCEPT, max_files=MAX_FILES,
                           max_mb=MAX_BYTES // 1_000_000), (422 if errors else 200)


def _period_text(form, state):
    from app.models.business.work_report import period_label
    return period_label(form.frequency, state["period"])


def _values(form, answers):
    """Saved answers as form values, to show them again."""
    out = {}
    for q in form.questions or []:
        value = answers.get(q["id"])
        if value is None or q["kind"] == "choices":
            continue
        if q["kind"] == "number":
            value = f"{value:g}" if isinstance(value, float) else str(value)
        out[f"q_{q['id']}"] = value
    out["_choices"] = {q["id"]: answers.get(q["id"], []) for q in form.questions or [] if q["kind"] == "choices"}
    return out


def _picked(form, values):
    if hasattr(values, "getlist"):
        return {q["id"]: values.getlist(f"q_{q['id']}") for q in form.questions or [] if q["kind"] == "choices"}
    return values.get("_choices", {}) if values else {}


@bp.route("/r/<code>")
@require_role(Role.VIEW_ONLY)
def view(code):
    report = _report(code)
    return render_template("business/workreports/view.html", page_title=report.form.title,
                           page_detail=f"{report.user_name} · {report.period_label}", report=report,
                           editable=can_change(report, current_user))


@bp.route("/file/<code>")
@require_role(Role.VIEW_ONLY)
def file(code):
    f = scoped(WorkReportFile).filter(WorkReportFile.code == (code or "").lower()).first_or_404()
    if not can_read(f.report, current_user):
        abort(404)
    data = f.data
    if not data:                                     # only files in Vercel Blob exist
        abort(404)
    response = send_file(BytesIO(data), mimetype=f.mime, download_name=f.filename,
                         as_attachment=request.args.get("download") == "1")
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return response


@bp.route("/file/<code>/delete", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def delete_file(code):
    f = scoped(WorkReportFile).filter(WorkReportFile.code == (code or "").lower()).first_or_404()
    report = f.report
    if not can_change(report, current_user):
        abort(403)
    if not report.answers and len(report.files) == 1:
        flash("This is the only thing in your report. Add answers or another file first.", "error")
    else:
        db.session.delete(f)
        db.session.commit()
        flash("File removed.", "success")
    return redirect(url_for("workreports.fill", code=report.form.code))


# ------------------------------------------------------------------ the forms (administrators)

@bp.route("/new", methods=["POST"])
@require_role(ADMIN)
def new():
    """Step 1: name and days. The report is a draft (nobody fills it) until its last step."""
    form = request.form
    try:
        f = svc.start(current_user, form.get("title", ""), form.get("frequency", ""), form.getlist("days"))
        db.session.flush()
        audit("work_report.form_save", f"{f.title} (draft)")
        db.session.commit()
    except ReportError as e:
        db.session.rollback()
        return _admin_index({"step": "details", "error": str(e),
                             "form": {"title": form.get("title", ""), "frequency": form.get("frequency") or "daily",
                                      "days": [int(d) for d in form.getlist("days") if d.isdigit()], "draft": True,
                                      "actions": {"details": url_for("workreports.new")}}}, 422)
    return redirect(url_for("workreports.index", next=f.code))


@bp.route("/<code>/step/<step>", methods=["POST"])
@require_role(ADMIN)
def step(code, step):
    """A draft's next step (the last one turns it on), or a change to a report's name, days, people or questions."""
    f = _form(code)
    try:
        made = svc.save_step(f, step, request.form)
        audit("work_report.form_save", f"{f.title}: {step}")
        db.session.commit()
    except ReportError as e:
        db.session.rollback()
        shown = form_json(_form(code))
        posted = request.form
        if step == "details":
            shown.update(title=posted.get("title", ""), frequency=posted.get("frequency") or shown["frequency"],
                         days=[int(d) for d in posted.getlist("days") if d.isdigit()])
        elif step == "who":
            shown.update(everyone=posted.get("who") != "chosen",
                         people=[int(i) for i in posted.getlist("people") if i.isdigit()])
        elif isinstance(svc.json_list(posted.get("questions")), list):
            shown["questions"] = svc.json_list(posted.get("questions"))
        return _admin_index({"step": step, "form": shown, "error": str(e)}, 422)
    if f.draft:
        return redirect(url_for("workreports.index", next=f.code))
    flash("Report made and on: the people who fill it see it now." if made
          else "Report saved. The people who fill it see the change now.", "success")
    return redirect(url_for("workreports.index"))


@bp.route("/<code>/active", methods=["POST"])
@require_role(ADMIN)
def toggle(code):
    form = _form(code)
    if form.draft:
        return redirect(url_for("workreports.index", next=form.code))
    form.is_active = not form.is_active
    audit("work_report.form_on" if form.is_active else "work_report.form_off", form.title)
    db.session.commit()
    flash(f"{form.title} is on again: people fill it and get reminders." if form.is_active
          else f"{form.title} is paused: nobody fills it or gets reminders. Its reports are kept.", "success")
    return redirect(url_for("workreports.index"))


@bp.route("/<code>/delete", methods=["POST"])
@require_role(ADMIN)
def delete(code):
    form = _form(code)
    audit("work_report.form_delete", f"{form.title} ({len(form.reports)} reports)")
    db.session.delete(form)
    db.session.commit()
    flash("Report and everything sent for it deleted.", "success")
    return redirect(url_for("workreports.index"))


@bp.route("/r/<code>/delete", methods=["POST"])
@require_role(ADMIN)
def delete_report(code):
    report = _report(code)
    audit("work_report.delete", f"{report.form.title} by {report.user_name}, {report.period}")
    db.session.delete(report)
    db.session.commit()
    flash("Report deleted.", "success")
    return redirect(url_for("workreports.index"))
