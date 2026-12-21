"""Surveys → Audits (administrators: an audit shows stock value and cash): make audit jobs in steps (pop-ups: a draft
until its last step) and give each to one auditor (now or later),
follow them (picked or not, how far), read them, download the report, and correct stock to what was counted. The
auditors do the jobs on their own page (jobs.py)."""
from io import BytesIO

from flask import Response, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from app.extensions import db
from app.models import BusinessAudit, BusinessAuditPhoto, Role
from app.models.business.business_audit import DEFAULT_CHECKLIST, SECTIONS
from app.routes.business.audits import bp
from app.routes.business.audits import services as svc
from app.utils.audit import audit as log
from app.utils.i18n import translate
from app.utils.permissions import require_role
from app.utils.tenant import scoped

ROLE = Role.ADMIN


def _audit(code):
    return scoped(BusinessAudit).filter(BusinessAudit.token == (code or "").lower()).first_or_404()


def _safe_name(text, fallback="audit"):
    return ("".join(c if c.isalnum() or c in " -_" else " " for c in text).strip() or fallback)[:60]


def draft_json(a):
    """What a draft's step pop-ups are filled with."""
    d = svc.draft_of(a)
    return {"code": a.token, "title": a.title, "note": a.note or "", "assigned": str(a.assigned_id or "later"),
            "sections": a.sections or [], "locations": d.get("locations", []), "blind": bool(a.blind),
            "checklist": d.get("checklist", ""), "steps": svc.steps(a),
            "actions": {k: url_for("audits.step", code=a.token, step=k) for k, _ in svc.STEPS}}


@bp.route("/")
@require_role(ROLE)
def index(reopen=None, status=200):
    """Every job: drafts (their steps, Continue), then the others. ?next=<code> opens that draft's next step;
    reopen: a step whose save didn't pass, opened again with what was typed and why."""
    from app.routes.business.stock.locations import location_summary, sync_business

    audits = scoped(BusinessAudit).order_by(BusinessAudit.created_at.desc()).all()
    sync_business(current_user.business_id)
    places = [(loc, n) for loc, n, q in location_summary(current_user.business_id) if q > 0]
    db.session.commit()
    if reopen is None and request.args.get("next"):
        a = next((x for x in audits if x.token == request.args["next"] and x.status == "draft"), None)
        nxt = a and svc.next_step(a)
        if nxt:
            reopen = {"step": nxt["key"], "job": draft_json(a), "error": ""}
    groups = [  # top to bottom: what still needs the administrator first
        ("drafts", "Not finished", "Steps still to write: nobody sees these yet",
         [a for a in audits if a.status == "draft"]),
        ("made", "Completed", "Made: waiting for the auditor, or being done",
         [a for a in audits if a.status in ("open", "closed")]),
        ("sent", "Submitted", "Sent by the auditor: read each one, then mark it as reviewed",
         [a for a in audits if a.status == "submitted" and not a.reviewed_at]),
        ("reviewed", "Reviewed", "Read and checked",
         [a for a in audits if a.status == "submitted" and a.reviewed_at]),
    ]
    return render_template("business/audits/index.html", page_title="Audits",
                           page_detail=f"{len(audits)} audits", audits=audits, groups=groups, progress=svc.progress,
                           auditors=svc.auditors(current_user.business_id), steps=svc.steps, draft_json=draft_json,
                           next_step=svc.next_step, sections=SECTIONS, places=places, reopen=reopen,
                           error=(reopen or {}).get("error") or None,          # (for the desktop app: bridge.py)
                           default_checklist="\n".join(translate(q) for q in DEFAULT_CHECKLIST)), status


@bp.route("/new", methods=["POST"])
@require_role(ROLE)
def new():
    """Step 1: name, instructions, who does it. The job is a draft until its last step."""
    form = request.form
    try:
        a = svc.start(current_user, title=form.get("title", ""), note=form.get("note", ""), assigned=form.get("assigned"))
        db.session.flush()
        log("audit.create", f"Audit {a.title} (draft)")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        return index({"step": "details", "error": str(e),
                      "job": {"title": form.get("title", ""), "note": form.get("note", ""),
                              "assigned": form.get("assigned", "later"), "actions": {"details": url_for("audits.new")}}}, 422)
    return redirect(url_for("audits.index", next=a.token))


@bp.route("/<code>/step/<step>", methods=["POST"])
@require_role(ROLE)
def step(code, step):
    """Steps 1-4 of a draft (svc.save_step); the last one makes the job and tells the auditor."""
    a = _audit(code)
    try:
        made = svc.save_step(a, current_user, step, request.form)
        if made:
            svc.tell_auditors(a)
        log("audit.made" if made else "audit.step", f"Audit {a.title}: {step}")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        job = draft_json(_audit(code))
        form = request.form
        job.update({k: form.get(k, job[k]) for k in ("title", "note", "assigned", "checklist") if k in form})
        if step == "check":
            job["sections"] = form.getlist("sections")
        if step == "stock":
            job["locations"], job["blind"] = [int(x) for x in form.getlist("locations") if x.isdigit()], form.get("blind") == "1"
        return index({"step": step, "job": job, "error": str(e)}, 422)
    if not made:
        return redirect(url_for("audits.index", next=a.token))
    if a.assigned_id:
        flash(f"Audit job “{a.title}” is ready for {a.assigned_name}. They were told; it shows in their Audit jobs.", "success")
    else:
        flash(f"Audit job “{a.title}” is ready. Give it to an auditor when you are ready: until then nobody can pick it.", "success")
    return redirect(url_for("audits.index"))


@bp.route("/<code>")
@require_role(ROLE)
def view(code):
    a = _audit(code)
    if a.status == "draft":                         # a draft has no page yet: carry on with its steps
        return redirect(url_for("audits.index", next=a.token))
    done, total = svc.progress(a)
    now, applied = {}, svc.applied_lines(a)
    if applied:                                   # after Correct stock: what Stock holds now, to compare
        from app.models import ProductLocation
        from app.utils.tenant import for_business
        now = {(pl.product_id, pl.location_id): pl.quantity for pl in for_business(ProductLocation, a.business_id)}
    return render_template("business/audits/view.html", now_qty=now, applied=applied, page_title=a.title,
                           page_detail={"open": "In progress", "submitted": "Sent by the auditor", "closed": "Closed"}[a.status],
                           audit=a, res=svc.results(a), done=done, total=total,
                           photos=a.photos, currency=current_user.business.currency,
                           auditors=svc.auditors(current_user.business_id))


@bp.route("/<code>/open", methods=["POST"])
@require_role(ROLE)
def toggle(code):
    """Close a job that isn't sent (nobody can pick or change it), or open it again. A sent job stays locked."""
    a = _audit(code)
    if a.status == "submitted":
        flash("This audit was signed and sent, so it is locked.", "error")
        return redirect(url_for("audits.view", code=a.token))
    if a.status == "draft":
        return redirect(url_for("audits.index", next=a.token))
    if a.status == "open":
        a.status = "closed"
        flash("Audit job closed: nobody can pick it or change it.", "success")
    else:
        a.status = "open"
        flash("Audit job open again: " + (f"{a.auditor_name} can carry on." if a.is_taken
                                          else f"{a.assigned_name} can pick it." if a.assigned_id
                                          else "give it to an auditor so they can pick it."), "success")
    log("audit.open" if a.status == "open" else "audit.close", f"Audit {a.title}")
    db.session.commit()
    return redirect(url_for("audits.view", code=a.token))


@bp.route("/<code>/reviewed", methods=["POST"])
@require_role(ROLE)
def reviewed(code):
    """A sent audit read and checked by an administrator (Audits → Reviewed), or back to To review."""
    a = _audit(code)
    if a.status != "submitted":
        flash("Only an audit the auditor sent can be reviewed.", "error")
        return redirect(url_for("audits.view", code=a.token))
    if a.reviewed_at:
        a.reviewed_at, a.reviewed_by_name = None, None
        flash("Back to To review.", "success")
    else:
        from datetime import datetime
        a.reviewed_at, a.reviewed_by_name = datetime.now().astimezone(), current_user.full_name
        flash(f"“{a.title}” is reviewed. It is under Reviewed on the Audits page.", "success")
    log("audit.reviewed" if a.reviewed_at else "audit.unreviewed", f"Audit {a.title}")
    db.session.commit()
    return redirect(url_for("audits.view", code=a.token))


@bp.route("/<code>/give", methods=["POST"])
@require_role(ROLE)
def give(code):
    """Give the job to an auditor (or change who, or Later: nobody yet), while nobody has picked it."""
    a = _audit(code)
    try:
        who = svc.give(a, request.form.get("assigned", ""))
        if who is not None:
            svc.tell_auditors(a)
        log("audit.give", f"Audit {a.title}: {who.full_name if who else 'nobody yet'}")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("audits.view", code=a.token))
    if who is not None:
        flash(f"“{a.title}” is now for {who.full_name}. They were told and can pick it.", "success")
    else:
        flash(f"“{a.title}” is given to nobody yet: no auditor can pick it.", "success")
    return redirect(url_for("audits.view", code=a.token))


@bp.route("/<code>/delete", methods=["POST"])
@require_role(ROLE)
def delete(code):
    a = _audit(code)
    log("audit.delete", f"Audit {a.title}")
    db.session.delete(a)
    db.session.commit()
    flash("Audit and its photos deleted.", "success")
    return redirect(url_for("audits.index"))


@bp.route("/<code>/apply", methods=["POST"])
@require_role(ROLE)
def apply(code):
    a = _audit(code)
    try:
        n = svc.apply_counts(a, current_user)
        log("audit.apply", f"Audit {a.title}: {n} products corrected")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("audits.view", code=a.token))
    flash(f"Stock corrected for {n} products. Each correction is in Stock with the note \"Audit\".", "success")
    return redirect(url_for("audits.view", code=a.token))


@bp.route("/<code>/undo", methods=["POST"])
@require_role(ROLE)
def undo(code):
    a = _audit(code)
    try:
        n = svc.undo_counts(a, current_user)
        log("audit.undo", f"Audit {a.title}: correction undone for {n} products")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("audits.view", code=a.token))
    flash(f"Correction undone: stock is back to what it was before, for {n} products.", "success")
    return redirect(url_for("audits.view", code=a.token))


@bp.route("/<code>/lines/<line>/<action>", methods=["POST"])
@require_role(ROLE)
def line(code, line, action):
    """Correct one product to what was counted, or undo that (the Decision column)."""
    a = _audit(code)
    if action not in ("correct", "undo"):
        abort(404)
    try:
        r = (svc.apply_line if action == "correct" else svc.undo_line)(a, current_user, line)
        log(f"audit.line_{action}", f"Audit {a.title}: {r['name']} at {r['location']}")
        db.session.commit()
    except svc.AuditError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("audits.view", code=a.token, _anchor=f"line-{line}"))
    if action == "correct":
        flash(f"{r['name']}: stock set to the {r['count']:,} counted.", "success")
    else:
        flash(f"{r['name']}: correction undone, stock is back to what it was.", "success")
    return redirect(url_for("audits.view", code=a.token, _anchor=f"line-{line}"))


@bp.route("/<code>/report.<fmt>")
@require_role(ROLE)
def download(code, fmt):
    from app.routes.business.audits.pdf import closing
    from app.routes.business.reports import excel, pdf

    a = _audit(code)
    rep = svc.report(a, current_user)
    name = _safe_name(a.title)
    if fmt == "pdf":
        rep.closing = closing(a)
        return send_file(BytesIO(pdf.render(rep)), as_attachment=True, download_name=f"{name}.pdf",
                         mimetype="application/pdf")
    if fmt == "xlsx":
        return send_file(BytesIO(excel.render(rep)), as_attachment=True, download_name=f"{name}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    abort(404)


@bp.route("/<code>/sheet.pdf")
@require_role(ROLE)
def sheet(code):
    from app.routes.business.audits.pdf import count_sheet

    a = _audit(code)
    return send_file(BytesIO(count_sheet(a)), as_attachment=True, download_name=f"{_safe_name(a.title)} - count sheet.pdf",
                     mimetype="application/pdf")


@bp.route("/<code>/photos/<pcode>.jpg")
@require_role(ROLE)
def photo(code, pcode):
    a = _audit(code)
    p = BusinessAuditPhoto.query.filter_by(audit_id=a.id, code=pcode).first_or_404()
    data = p.data
    if not data:                                     # only files in Vercel Blob exist
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@bp.route("/<code>/signature.png")
@require_role(ROLE)
def signature(code):
    a = _audit(code)
    if not a.signature:
        abort(404)
    return Response(a.signature, mimetype="image/png", headers={"Cache-Control": "private, no-cache"})
