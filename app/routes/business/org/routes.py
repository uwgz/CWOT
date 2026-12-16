"""Org chart: business partners above the business, and under it who reports to whom (from the employee list)."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Employee, Partner, Role
from app.routes.business.org.forms import PartnerForm
from app.routes.business.org import bp
from app.utils.audit import audit
from app.utils.refs import employee_or_404
from app.utils.permissions import require_role
from app.utils.tenant import scoped


class OrgError(Exception):
    pass


def team_below(employee, people):
    """Ids of everyone who reports to this employee, directly or further down."""
    below, todo = set(), [employee.id]
    children = {}
    for p in people:
        children.setdefault(p.manager_id, []).append(p.id)
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in below:
                below.add(child)
                todo.append(child)
    return below


def set_manager(employee, manager_id, people):
    if manager_id is None:
        employee.manager_id = None
        return
    manager = next((p for p in people if p.id == manager_id), None)
    if manager is None:
        raise OrgError("Pick someone from your business.")
    if manager.id == employee.id:
        raise OrgError("Someone can't report to themselves.")
    if manager.id in team_below(employee, people):
        raise OrgError(f"{manager.full_name} already reports to {employee.first_name}, so that would make a loop.")
    employee.manager_id = manager.id


def partner_json(pt):
    """What the partner window is filled with (Org chart and Partners page)."""
    from flask import url_for as _u
    return {"action": _u("partners.save", partner_id=pt.id), "delete": _u("partners.delete", partner_id=pt.id),
            "name": pt.name, "kind": pt.kind, "phone": pt.phone or "", "email": pt.email or "",
            "address": pt.address or "", "note": pt.note or ""}


@bp.route("/")
@require_role(Role.VIEW_ONLY)
def index():
    return _render()


def _render(partner_form=None, editing=None, status=200):
    """The page; with a partner form that didn't pass (saved from here on the Partners page's address), its window
    opens again with what is wrong."""
    people = scoped(Employee).filter(Employee.status != "left").order_by(Employee.first_name, Employee.last_name).all()
    ids = {p.id for p in people}
    children = {}
    for p in people:
        boss = p.manager_id if p.manager_id in ids else None   # a manager who left: show them at the top
        children.setdefault(boss, []).append(p)
    roots = children.get(None, [])
    managers = sum(1 for p in people if children.get(p.id))
    biggest = max((len(children[p.id]) for p in people if children.get(p.id)), default=0)
    return render_template(
        "business/org/index.html", page_title="Org chart", page_detail=f"{len(people)} people",
        roots=roots, children=children, people=people, managers=managers, biggest=biggest,
        can_edit=current_user.has_role(Role.MANAGER),
        below={p.id: sorted(team_below(p, people)) for p in people},
        partners=scoped(Partner).order_by(Partner.kind, Partner.name).all(),
        partner_types=Partner.TYPES,
        can_edit_partners=current_user.has_role(Role.ADMIN),
        partner_form=partner_form or PartnerForm(formdata=None),
        editing_partner=editing, partner_json=partner_json,
        open_modal="partnerModal" if partner_form is not None else None,
    ), status


@bp.route("/<ref>/manager", methods=["POST"])
@require_role(Role.MANAGER)
def change_manager(ref):
    employee = employee_or_404(ref)
    people = scoped(Employee).filter(Employee.status != "left").all()
    raw = request.form.get("manager_id", "")
    try:
        set_manager(employee, int(raw) if raw.isdigit() else None, people)
    except OrgError as e:
        flash(str(e), "error")
        return redirect(url_for("org.index"))
    boss = next((p for p in people if p.id == employee.manager_id), None)
    audit("org.reports_to", f"{employee.full_name} -> {boss.full_name if boss else 'top'}")
    db.session.commit()
    flash(f"{employee.full_name} now reports to {boss.full_name}" if boss
          else f"{employee.full_name} is now at the top of the chart", "success")
    return redirect(url_for("org.index"))
