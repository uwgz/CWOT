"""Documents (/<business>/documents/): contracts, licences, policies … each shared with a chosen group."""
from io import BytesIO

from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from app.extensions import db
from app.models import BusinessDocument, Role
from app.models.business.document import VISIBILITY
from app.routes.business.documents import bp
from app.routes.business.documents.forms import DocumentForm
from app.routes.business.documents.services import (ACCEPT, MAX_BYTES, OPENS_IN_BROWSER, DocumentError, can_change, delete,
                                           employee_choices, update, upload, visibility_choices, visible_documents)
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import get_scoped_or_404

UPLOAD_ROLE = Role.MANAGER


def _render(form=None, open_modal=None, status=200):
    docs = visible_documents(current_user)
    can_upload = current_user.has_role(UPLOAD_ROLE)
    show = request.args.get("show", "")
    shown = [d for d in docs if not show or d.visibility == show]
    people = employee_choices(current_user) if can_upload else []
    from app.routes.business.documents.payments import page_context

    return render_template(
        "business/documents/index.html", page_title="Documentation", page_detail=f"{len(docs)} documents you can see",
        **page_context(current_user),
        docs=shown, total=len(docs), counts={v: sum(1 for d in docs if d.visibility == v) for v in VISIBILITY},
        show=show, form=form or DocumentForm(formdata=None), open_modal=open_modal, can_upload=can_upload,
        changeable={d.id for d in docs if can_change(current_user, d)}, visibility_choices=visibility_choices(current_user),
        people=[{"id": e.id, "name": e.full_name, "job": e.job_title or "",
                 "role": e.user.role_label if e.user else "No sign-in (counts as Staff)"} for e in people],
        accept=ACCEPT, max_mb=MAX_BYTES // 1_000_000, opens_in_browser=OPENS_IN_BROWSER,
    ), status


def _doc_or_404(doc_id):
    doc = get_scoped_or_404(BusinessDocument, doc_id)
    if not doc.can_see(current_user):
        abort(404)                          # not "forbidden": don't even say it exists
    return doc


@bp.route("/")
@require_role(Role.VIEW_ONLY)
def index():
    return _render()


def _valid(form):
    """The form's own checks, and on the website a note (the Windows app keeps its own rules)."""
    ok = form.validate_on_submit()
    if ok and not (form.note.data or "").strip() and not request.environ.get("cw.bridged"):
        form.note.errors = list(form.note.errors) + ["Add a note, e.g. what it is for"]
        ok = False
    return ok


@bp.route("/upload", methods=["POST"])
@require_role(UPLOAD_ROLE)
def upload_document():
    form = DocumentForm()
    if not _valid(form):
        return _render(form, "documentModal", 422)
    try:
        doc = upload(current_user, title=form.title.data, note=form.note.data, visibility=form.visibility.data,
                     employee_id=form.employee_id.data, file=request.files.get("file"))
    except DocumentError as e:
        db.session.rollback()
        getattr(form, e.field).errors = [str(e)]
        return _render(form, "documentModal", 422)
    audit("document.upload", f"{doc.title} ({doc.filename}) · {doc.visibility_label}")
    db.session.commit()
    flash(f"{doc.title} uploaded · visible to {doc.visibility_label.lower() if doc.visibility != 'person' else doc.visibility_label + ' and higher roles'}.", "success")
    return redirect(url_for("documents.index"))


@bp.route("/<int:doc_id>/edit", methods=["POST"])
@require_role(UPLOAD_ROLE)
def edit_document(doc_id):
    doc = _doc_or_404(doc_id)
    form = DocumentForm()
    if not _valid(form):
        return _render(form, "documentModal", 422)
    try:
        update(current_user, doc, title=form.title.data, note=form.note.data, visibility=form.visibility.data,
               employee_id=form.employee_id.data)
    except DocumentError as e:
        db.session.rollback()
        getattr(form, e.field).errors = [str(e)]
        return _render(form, "documentModal", 422)
    audit("document.edit", f"{doc.title} · {doc.visibility_label}")
    db.session.commit()
    flash(f"{doc.title} saved.", "success")
    return redirect(url_for("documents.index"))


@bp.route("/<int:doc_id>/delete", methods=["POST"])
@require_role(UPLOAD_ROLE)
def delete_document(doc_id):
    doc = _doc_or_404(doc_id)
    title = doc.title
    try:
        delete(current_user, doc)
    except DocumentError as e:
        flash(str(e), "error")
        return redirect(url_for("documents.index"))
    audit("document.delete", title)
    db.session.commit()
    flash(f"{title} deleted.", "success")
    return redirect(url_for("documents.index"))


@bp.route("/<int:doc_id>/file")
@require_role(Role.VIEW_ONLY)
def open_document(doc_id):
    """The file itself: PDFs, pictures and text open in the browser; Word/Excel download (or ?download=1)."""
    doc = _doc_or_404(doc_id)
    inline = doc.mime in OPENS_IN_BROWSER and not request.args.get("download")
    data = doc.data
    if not data:                                     # only files in Vercel Blob exist
        abort(404)
    response = send_file(BytesIO(data), mimetype=doc.mime, as_attachment=not inline, download_name=doc.filename,
                         max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if doc.mime != "application/pdf":       # (a locked-down page breaks the browser's PDF viewer, so not for PDFs)
        response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    return response
