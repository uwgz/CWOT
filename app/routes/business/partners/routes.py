"""Customers: the known customers (a walk-in customer needs none). Staff look (they pick them in an order);
managers and administrators add and change them, administrators remove them. Each one's debt: what their orders still
owe (a known customer may pay part later: sales/orders.py check_credit). The code keeps its first name, "partner"."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Partner, Role, Sale
from app.routes.business.org.forms import PartnerForm
from app.routes.business.partners import bp
from app.routes.business.partners.services import apply_form, remove
from app.utils.permissions import require_role
from app.utils.tenant import get_scoped_or_404, scoped


def partner_json(pt):
    """What the customer window is filled with."""
    return {"action": url_for("partners.save", partner_id=pt.id), "delete": url_for("partners.delete", partner_id=pt.id),
            "name": pt.name, "phone": pt.phone or "", "email": pt.email or "", "address": pt.address or "",
            "note": pt.note or ""}


@bp.route("/")
@require_role(Role.STAFF)
def index(form=None, editing=None, status=200):
    from app.routes.business.sales.orders import owed_by_all

    q = (request.args.get("q") or "").strip()
    rows, close = scoped(Partner).order_by(func.lower(Partner.name)), False
    if q:                                 # nothing exact: the same search forgiving typos (utils/search.py)
        from app.utils.search import search
        partners, close = search(rows, q, Partner.name, Partner.phone, Partner.email, Partner.address)
    else:
        partners = rows.all()
    # orders per customer, and the last one
    orders = dict(
        (pid, (n, last)) for pid, n, last in db.session.query(Sale.partner_id, func.count(Sale.id), func.max(Sale.sold_on))
        .filter(Sale.business_id == current_user.business_id, Sale.partner_id.isnot(None))
        .group_by(Sale.partner_id).all()
    )
    owes = owed_by_all(current_user.business_id)
    total = scoped(Partner).count()
    return render_template(
        "business/partners/index.html", page_title="Customers", page_detail=f"{total}",
        partners=partners, total=total, orders=orders, owes=owes, owed=sum(owes.values()), q=q, close_match=close,
        can_edit_partners=current_user.has_role(Role.MANAGER), can_remove=current_user.has_role(Role.ADMIN),
        partner_json=partner_json, partner_form=form or PartnerForm(formdata=None), editing_partner=editing,
        open_modal="partnerModal" if form is not None else None,
    ), status


@bp.route("/save", methods=["POST"])
@bp.route("/<int:partner_id>/save", methods=["POST"])
@require_role(Role.MANAGER)
def save(partner_id=None):
    partner = get_scoped_or_404(Partner, partner_id) if partner_id else None
    form = PartnerForm()
    valid = form.validate_on_submit()
    if valid and not (form.note.data or "").strip():
        form.note.errors = list(form.note.errors) + ["Add a note, e.g. Orders every Monday"]
        valid = False
    if not valid:
        return index(form=form, editing=partner, status=422)
    partner, is_new = apply_form(partner, form)
    db.session.commit()
    flash(f"{partner.name} {'added' if is_new else 'updated'}", "success")
    return redirect(url_for("partners.index"))


@bp.route("/<int:partner_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete(partner_id):
    name = remove(get_scoped_or_404(Partner, partner_id))
    db.session.commit()
    flash(f"{name} removed. Their past orders keep the name.", "success")
    return redirect(url_for("partners.index"))
