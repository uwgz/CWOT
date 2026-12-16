"""⋮ › Proof on orders, purchases and Finance entries (business/_proof_modal.html, via fetch). Anyone who sees the
line adds (Finance: managers and up); managers and administrators remove. An order lists its receipt first."""
import secrets
from io import BytesIO

from flask import abort, jsonify, request, send_file, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Proof, Role, Sale, StockMovement, Transaction
from app.models.business.proof import PROOFS_EACH
from app.routes.business.documents.services import OPENS_IN_BROWSER, DocumentError, read_upload
from app.routes.business.proofs import bp
from app.utils.audit import audit
from app.utils.i18n import translate
from app.utils.permissions import require_role
from app.utils.tenant import scoped

SEE = {"order": Role.STAFF, "purchase": Role.STAFF, "transaction": Role.MANAGER}
REMOVE_ROLE = Role.MANAGER
PICTURES_AND_PDF = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp"


def _record(kind, record_id):
    """The order, purchase or transaction (this business's), or 404 — and 403 for a role that doesn't see it."""
    if kind not in SEE:
        abort(404)
    if not current_user.has_role(SEE[kind]):
        abort(403)
    if kind == "order":
        found = scoped(Sale).filter(Sale.id == record_id).first()
    elif kind == "purchase":
        found = scoped(StockMovement).filter(StockMovement.id == record_id,
                                             StockMovement.kind.in_(("purchase", "opening"))).first()
    else:
        found = scoped(Transaction).filter(Transaction.id == record_id).first()
    if found is None:
        abort(404)
    return found


def _files(kind, record_id):
    return scoped(Proof).filter_by(kind=kind, record_id=record_id).order_by(Proof.id).all()


def _answer(kind, record, status=200, error=None):
    from app.utils.i18n import short_date

    files = [{"code": p.code, "name": p.filename, "size": p.size, "picture": p.mime.startswith("image/"),
              "url": url_for("proofs.open_proof", code=p.code), "by": p.user.full_name if p.user else "",
              "on": short_date(p.created_at)} for p in _files(kind, record.id)]
    receipt = None
    if kind == "order":                                   # the order's own receipt, always first
        receipt = {"name": translate("Receipt {no}", no=record.invoice_no),
                   "url": url_for("sales.receipt", ref=record.ref, view=1)}
    return jsonify(ok=error is None, error=translate(error) if error else None, files=files, receipt=receipt,
                   most=PROOFS_EACH, can_remove=current_user.has_role(REMOVE_ROLE)), status


@bp.route("/<kind>/<int:record_id>")
@require_role(Role.STAFF)
def list_proofs(kind, record_id):
    return _answer(kind, _record(kind, record_id))


@bp.route("/<kind>/<int:record_id>", methods=["POST"])
@require_role(Role.STAFF)
def add_proof(kind, record_id):
    record = _record(kind, record_id)
    if len(_files(kind, record.id)) >= PROOFS_EACH:
        return _answer(kind, record, 422, translate("At most {n} files. Remove one first.", n=PROOFS_EACH))
    try:
        name, mime, data = read_upload(request.files.get("file"))
    except DocumentError as e:
        return _answer(kind, record, 422, str(e))
    if mime not in PICTURES_AND_PDF:
        return _answer(kind, record, 422, "Add a PDF or a picture (PNG, JPG).")
    db.session.add(Proof(business_id=current_user.business_id, kind=kind, record_id=record.id, code=secrets.token_hex(8),
                         filename=name, mime=mime, size=len(data), data=data, user_id=current_user.id))
    audit("proof.add", f"{kind} {record.id}: {name}")
    db.session.commit()
    return _answer(kind, record)


@bp.route("/file/<code>/delete", methods=["POST"])
@require_role(REMOVE_ROLE)
def delete_proof(code):
    p = scoped(Proof).filter_by(code=code).first_or_404()
    record = _record(p.kind, p.record_id)
    kind = p.kind
    db.session.delete(p)
    audit("proof.delete", f"{kind} {record.id}: {p.filename}")
    db.session.commit()
    return _answer(kind, record)


@bp.route("/file/<code>")
@require_role(Role.STAFF)
def open_proof(code):
    p = scoped(Proof).filter_by(code=code).first_or_404()
    _record(p.kind, p.record_id)                          # the same people who see the line
    data = p.data
    if not data:
        abort(404)
    inline = p.mime in OPENS_IN_BROWSER
    response = send_file(BytesIO(data), mimetype=p.mime, as_attachment=not inline, download_name=p.filename)
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
