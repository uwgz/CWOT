"""Audit jobs (/<business>/audit-jobs/): the only page of an auditor (Role.AUDITOR). They see the open jobs and pick
the ones given to them (a job given to nobody yet can't be picked); a job stays theirs until they sign and send it;
then it is locked. Saving needs
the signed-in auditor who picked the job and an X-Audit header (the page's own requests; no expiring CSRF token,
because an audit can take hours on one page)."""
import base64
import secrets
from datetime import datetime, timezone

from flask import Response, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from app.extensions import csrf, db
from app.models import BusinessAudit, BusinessAuditPhoto, Role
from app.routes.business.audits import jobs_bp as bp
from app.routes.business.audits import services as svc
from app.routes.business.audits.routes import _safe_name
from app.routes.business.media import logo_url
from app.utils.audit import audit as log
from app.utils.i18n import translate
from app.utils.images import ImageError, picture_jpeg, signature_png
from app.utils.permissions import auditor_required
from app.utils.tenant import scoped
from config import BUSINESS_PREFIX


def _now():
    return datetime.now(timezone.utc)


def _job(code):
    return scoped(BusinessAudit).filter(BusinessAudit.token == (code or "").lower()).first_or_404()


def _mine(a):
    return a.auditor_id == current_user.id


def _ajax_ok(a):
    """Saves, photos and sending: the auditor who picked the job, from our page."""
    if not _mine(a) or request.headers.get("X-Audit") != "1":
        abort(403)


def _error(message, status):
    return jsonify(ok=False, error=translate(message)), status


@bp.route("/")
@auditor_required
def index():
    """Every job of the business that an auditor may see: open ones (to pick, or picked), and the ones this auditor did."""
    audits = scoped(BusinessAudit).order_by(BusinessAudit.created_at.desc()).all()
    open_jobs = [a for a in audits if a.status == "open"]
    mine = [a for a in open_jobs if _mine(a)]
    waiting = [a for a in open_jobs if not a.is_taken]
    others = [a for a in open_jobs if a.is_taken and not _mine(a)]
    done = [a for a in audits if a.status != "open" and _mine(a)]
    return render_template("business/audits/jobs.html", page_title="Audit jobs",
                           page_detail=f"{len(waiting)} waiting · {len(mine)} yours", mine=mine, waiting=waiting,
                           others=others, done=done, progress=svc.progress)


@bp.route("/<code>/pick", methods=["POST"])
@auditor_required
def pick(code):
    a = _job(code)
    if _mine(a):
        return redirect(url_for("audit_jobs.view", code=a.token))
    if a.is_taken:
        flash(f"“{a.title}” was already picked by {a.auditor_name}.", "error")
        return redirect(url_for("audit_jobs.index"))
    if a.assigned_id is None:
        flash(f"“{a.title}” isn't given to anyone yet. You can pick it once an administrator gives it to you.", "error")
        return redirect(url_for("audit_jobs.index"))
    if a.assigned_id != current_user.id:
        flash(f"“{a.title}” is for {a.assigned_name}. You can only pick the jobs given to you.", "error")
        return redirect(url_for("audit_jobs.index"))
    if not svc.pick(a, current_user, _now()):
        db.session.rollback()
        flash(f"“{a.title}” can't be picked now: it was closed.", "error")
        return redirect(url_for("audit_jobs.index"))
    log("audit.pick", f"Audit {a.title}")
    db.session.commit()
    flash(f"“{a.title}” is yours. Everything is saved as you go; sign and send it when you are done.", "success")
    return redirect(url_for("audit_jobs.view", code=a.token))


@bp.route("/<code>")
@auditor_required
def view(code):
    """The job: the audit to fill in (theirs, open), the thank-you page once sent, or why it can't be opened."""
    a = _job(code)
    if not _mine(a):
        if a.is_taken:
            flash(f"“{a.title}” was picked by {a.auditor_name}.", "error")
        elif a.status == "open":
            flash(f"Pick “{a.title}” first." if a.may_pick(current_user)
                  else f"“{a.title}” is for {a.assigned_name}." if a.assigned_id
                  else f"“{a.title}” isn't given to anyone yet.", "error")
        return redirect(url_for("audit_jobs.index"))
    if a.status == "submitted":
        return render_template("business/audits/job_done.html", audit=a, business=a.business, page_title=a.title)
    if not a.accepting:
        return render_template("business/audits/job_closed.html", audit=a, business=a.business, page_title=a.title)
    done, total = svc.progress(a)
    return render_template("business/audits/job_fill.html", audit=a, business=a.business, logo=logo_url(a.business),
                           done=done, total=total, currency=a.business.currency,
                           photos=[{"code": p.code, "target": p.target, "caption": p.caption or ""} for p in a.photos])


@bp.route("/<code>/save", methods=["POST"])
@csrf.exempt
@auditor_required
def save(code):
    a = _job(code)
    _ajax_ok(a)
    if not a.accepting:
        return _error("This audit is no longer open.", 409)
    try:
        a.answers = svc.clean_answers(a, request.get_json(silent=True))
    except svc.AuditError as e:
        return _error(str(e), 422)
    a.saved_at = _now()
    db.session.commit()
    done, total = svc.progress(a)
    return jsonify(ok=True, done=done, total=total, saved=a.saved_at.isoformat())


@bp.route("/<code>/photos", methods=["POST"])
@csrf.exempt
@auditor_required
def add_photo(code):
    a = _job(code)
    _ajax_ok(a)
    if not a.accepting:
        return _error("This audit is no longer open.", 409)
    if len(a.photos) >= svc.MAX_PHOTOS:
        return _error(f"At most {svc.MAX_PHOTOS} photos in one audit.", 422)
    try:
        data = picture_jpeg(request.files.get("photo"))
    except ImageError as e:
        return _error(str(e), 422)
    target = "".join(ch for ch in request.form.get("target", "general") if ch.isalnum() or ch in ":_-")[:40] or "general"
    p = BusinessAuditPhoto(business_id=a.business_id, audit_id=a.id, code=secrets.token_hex(6), target=target,
                           caption=" ".join(request.form.get("caption", "").split())[:160] or None, size=len(data), data=data)
    db.session.add(p)
    db.session.commit()
    return jsonify(ok=True, code=p.code, target=p.target, url=url_for("audit_jobs.photo", code=a.token, pcode=p.code))


@bp.route("/<code>/photos/<pcode>.jpg")
@auditor_required
def photo(code, pcode):
    a = _job(code)
    if not _mine(a):
        abort(403)
    p = BusinessAuditPhoto.query.filter_by(audit_id=a.id, code=pcode).first_or_404()
    data = p.data
    if not data:                                     # only files in Vercel Blob exist
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@bp.route("/<code>/photos/<pcode>/delete", methods=["POST"])
@csrf.exempt
@auditor_required
def delete_photo(code, pcode):
    a = _job(code)
    _ajax_ok(a)
    if not a.accepting:
        return _error("This audit is no longer open.", 409)
    p = BusinessAuditPhoto.query.filter_by(audit_id=a.id, code=pcode).first_or_404()
    db.session.delete(p)
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/<code>/submit", methods=["POST"])
@csrf.exempt
@auditor_required
def submit(code):
    """Sign and send: locked from now on (nobody can change what was entered), and the administrators are told."""
    from app.routes.business.notifications.services import notify, people_with_role

    a = _job(code)
    _ajax_ok(a)
    if not a.accepting:
        return _error("This audit is no longer open.", 409)
    data = request.get_json(silent=True) or {}
    try:
        a.answers = svc.clean_answers(a, data.get("answers"))
        raw = str(data.get("signature") or "")
        if not raw.startswith("data:image/png;base64,"):
            raise ImageError("Sign in the box.")
        sig = signature_png(base64.b64decode(raw.split(",", 1)[1], validate=True))
    except svc.AuditError as e:
        return _error(str(e), 422)
    except (ImageError, ValueError):
        return _error("Sign in the box.", 422)
    a.auditor_name = current_user.full_name                              # as they are called when they send it
    a.auditor_detail = (current_user.email or current_user.username)[:160]
    a.signature, a.status = sig, "submitted"
    a.submitted_at = a.saved_at = _now()
    res = svc.results(a)
    bits = []
    if "stock" in res:
        bits.append(f"{res['stock']['differences']} stock differences")
    if "cash" in res and res["cash"]["diff"]:
        bits.append("a cash difference")
    if "documents" in res and res["documents"]["missing"]:
        bits.append(f"{res['documents']['missing']} missing receipts")
    title = f"Audit sent: {a.title}"
    body = f"{a.auditor_name} finished “{a.title}”" + (f" ({', '.join(bits)})." if bits else ".")
    notify(a.business_id, people_with_role(a.business_id, Role.ADMIN), kind="audit", key=f"audit:{a.id}:sent",
           title=title, body=body, link=f"{BUSINESS_PREFIX}/surveys/audits/{a.token}",
           email={"subject": title, "tone": "info",
                  "button": ("Open the audit", f"/{a.business.username}/surveys/audits/{a.token}")})
    log("audit.submit", f"Audit {a.title}")
    db.session.commit()
    return jsonify(ok=True, next=url_for("audit_jobs.view", code=a.token))


@bp.route("/<code>/sheet.pdf")
@auditor_required
def sheet(code):
    from io import BytesIO

    from app.routes.business.audits.pdf import count_sheet

    a = _job(code)
    if not _mine(a):
        abort(403)
    return send_file(BytesIO(count_sheet(a)), as_attachment=True, download_name=f"{_safe_name(a.title)} - count sheet.pdf",
                     mimetype="application/pdf")
