"""Partners: everyone the business works with, in one table (customers, suppliers, investors …). Staff can look (they
pick partners as customers of orders); administrators add, change and remove them. The Org chart shows the same list."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Partner, Role, Sale
from app.routes.business.org.forms import PartnerForm
from app.routes.business.org.routes import partner_json
from app.routes.business.partners import bp
from app.routes.business.partners.services import apply_form, remove
from app.utils.permissions import require_role
from app.utils.tenant import get_scoped_or_404, scoped


def _back():
    """Where to go after saving: the page the form was opened from (the Org chart or Partners)."""
    return url_for("org.index") if request.form.get("back") == "org" else url_for("partners.index")


@bp.route("/")
@require_role(Role.STAFF)
def index(form=None, editing=None, status=200):
    q = (request.args.get("q") or "").strip()
    kind = request.args.get("kind") or ""
    rows = scoped(Partner)
    if q:
        like = f"%{q}%"
        rows = rows.filter(Partner.name.ilike(like) | Partner.phone.ilike(like) | Partner.email.ilike(like)
                           | Partner.address.ilike(like))
    if kind in Partner.TYPES:
        rows = rows.filter(Partner.kind == kind)
    partners = rows.order_by(func.lower(Partner.name)).all()
    # orders per partner, and the last one
    orders = dict(
        (pid, (n, last)) for pid, n, last in db.session.query(Sale.partner_id, func.count(Sale.id), func.max(Sale.sold_on))
        .filter(Sale.business_id == current_user.business_id, Sale.partner_id.isnot(None))
        .group_by(Sale.partner_id).all()
    )
    total = scoped(Partner).count()
    return render_template(
        "business/partners/index.html", page_title="Partners", page_detail=f"{total}",
        partners=partners, total=total, orders=orders, q=q, kind=kind, partner_types=Partner.TYPES,
        can_edit_partners=current_user.has_role(Role.ADMIN), partner_json=partner_json,
        partner_form=form or PartnerForm(formdata=None, kind="Customer"), editing_partner=editing,
        open_modal="partnerModal" if form is not None else None,
    ), status


@bp.route("/save", methods=["POST"])
@bp.route("/<int:partner_id>/save", methods=["POST"])
@require_role(Role.ADMIN)
def save(partner_id=None):
    partner = get_scoped_or_404(Partner, partner_id) if partner_id else None
    form = PartnerForm()
    valid = form.validate_on_submit()
    if valid and not (form.note.data or "").strip():
        form.note.errors = list(form.note.errors) + ["Add a note, e.g. Orders every Monday"]
        valid = False
    if not valid:
        if request.form.get("back") == "org":
            from app.routes.business.org.routes import _render
            return _render(partner_form=form, editing=partner, status=422)
        return index(form=form, editing=partner, status=422)
    partner, is_new = apply_form(partner, form)
    db.session.commit()
    flash(f"{partner.name} {'added' if is_new else 'updated'}", "success")
    return redirect(_back())


@bp.route("/<int:partner_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete(partner_id):
    name = remove(get_scoped_or_404(Partner, partner_id))
    db.session.commit()
    flash(f"{name} removed. Their past orders keep the name.", "success")
    return redirect(_back())
