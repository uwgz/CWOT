"""Employees and Org chart for the desktop app; changes go through the website's forms (bridge.py).

    GET /api/v1/employees
    GET /api/v1/org
"""
from collections import Counter

from flask_login import current_user

from app.models import Employee, Partner, Role, SalaryPayment
from app.routes.api import bp
from app.routes.api.pages import _cur, _mj, _need
from app.utils.tenant import scoped


def _iso(dt):
    from app.models.mixins import as_utc

    return as_utc(dt).isoformat() if dt else None


@bp.route("/employees")
def employees_page():
    from app.routes.business.employees.routes import (ACCESS_DESCRIPTIONS, _access_choices, _can_change_status,
                                                      _can_manage)
    from app.routes.business.finance.services import salary_modal_context
    from app.models.business.payroll import period_key, period_label, shift_period
    from app.utils.timezones import DEFAULT, choices
    from datetime import date

    stop = _need(Role.MANAGER, "Team")
    if stop:
        return stop
    me = current_user._get_current_object()
    admin = me.has_role(Role.ADMIN)
    people = scoped(Employee).order_by(Employee.first_name, Employee.last_name).all()
    people.sort(key=lambda e: e.status == "left")
    current = [e for e in people if e.status != "left"]
    jobs = Counter(e.job_title for e in current)
    payroll = sum(e.salary for e in current)

    def row(e):
        u = e.user
        seen = None
        if admin and u is not None:
            how, _ = u.seen
            seen = {"how": how, "label": u.seen_short, "tone": u.seen_tone, "at": _iso(u.last_seen_at or u.last_login_at),
                    "device": u.last_device or None}
        manage = _can_manage(e)
        return {"id": e.id, "ref": e.ref, "name": e.full_name, "first_name": e.first_name, "last_name": e.last_name,
                "email": e.email or "", "phone": e.phone or "", "job_title": e.job_title,
                "start_date": e.start_date.isoformat() if e.start_date else None, "salary": _mj(e.salary),
                "access": u.role if u else "", "access_label": u.role_label if u else "", "has_login": u is not None,
                "username": u.username if u else "", "timezone": (u.timezone or "") if u else "",
                "self": u is not None and u.id == me.id,
                "status": e.status, "display_status": e.display_status,
                "status_now": "left" if e.status == "left" else ("inactive" if u and not u.is_active_account else "active"),
                "seen": seen,
                # online-and-offline businesses: this manager may take the business offline (desktop app)
                "offline": (bool(u.can_work_offline) if u is not None and u.role in (Role.MANAGER, Role.STAFF)
                            and me.business.offline_mode and me.business.offline_enabled and e.status != "left" else None),
                "can": {"edit": admin, "pay": admin and e.status != "left", "status": _can_change_status(e),
                        "manage": manage and e.status != "left", "delete": admin and not (u is not None and u.id == me.id)}}

    out = {
        "currency": _cur(), "admin": admin, "business": me.business.username, "offline_mode": bool(me.business.offline_mode),
        "kpis": {"headcount": len(current), "payroll": _mj(payroll),
                 "invited": sum(1 for e in people if e.display_status == "Invited"),
                 # (over the people who are paid a salary: an owner on 0 doesn't pull the average down)
                 "average": _mj(payroll / paid_people) if (paid_people := sum(1 for e in current if (e.salary or 0) > 0)) else 0},
        "people": [row(e) for e in people],
        "jobs": [{"name": n, "count": c} for n, c in jobs.most_common(6)],
        "access_choices": [{"key": k, "label": label} for k, label in _access_choices()],
        "access_all": [{"key": k, "label": ACCESS_DESCRIPTIONS[k]} for k, _ in Role.CHOICES],
        "job_titles": sorted({e.job_title for e in people if e.job_title}),
        "zones": [{"name": n, "label": label} for n, label in choices()],
        "business_zone": me.business.timezone or DEFAULT,
        "recent_payments": [],
        "salary": None,
    }
    if admin:
        pays = (scoped(SalaryPayment).order_by(SalaryPayment.paid_on.desc(), SalaryPayment.id.desc()).limit(5).all())
        out["recent_payments"] = [{"name": p.employee_name, "period": p.period_label, "date": p.paid_on.isoformat(),
                                   "net": _mj(p.net), "basic": _mj(p.basic), "bonus": _mj(p.bonus)} for p in pays]
        salary = salary_modal_context(me.business_id)
        this = period_key(date.today())
        out["salary"] = {"staff": salary["salary_staff"], "paid": salary["salary_paid"],
                         "periods": [{"key": k, "label": period_label(k)} for k in (this, shift_period(this, -1), shift_period(this, 1))]}
    return out


@bp.route("/org")
def org_page():
    from app.routes.business.org.routes import team_below

    stop = _need(Role.VIEW_ONLY, "Org chart")
    if stop:
        return stop
    people = scoped(Employee).filter(Employee.status != "left").order_by(Employee.first_name, Employee.last_name).all()
    ids = {p.id for p in people}
    children = {}
    for p in people:
        children.setdefault(p.manager_id if p.manager_id in ids else None, []).append(p.id)
    partners = scoped(Partner).order_by(Partner.kind, Partner.name).all()
    return {
        "business": current_user.business.name,
        "can_edit": current_user.has_role(Role.MANAGER), "can_edit_partners": current_user.has_role(Role.ADMIN),
        "people": [{"id": p.id, "ref": p.ref, "name": p.full_name, "first_name": p.first_name, "job_title": p.job_title,
                    "role": p.user.role_label if p.user else "",
                    "manager_id": p.manager_id if p.manager_id in ids else None,
                    "below": sorted(team_below(p, people))} for p in people],
        "roots": children.get(None, []),
        "children": {str(k): v for k, v in children.items() if k is not None},
        "managers": sum(1 for p in people if children.get(p.id)),
        "biggest": max((len(children[p.id]) for p in people if children.get(p.id)), default=0),
        "partners": [{"id": pt.id, "name": pt.name, "kind": pt.kind, "contact": pt.reach, "note": pt.note or "",
                      "phone": pt.phone or "", "email": pt.email or "", "address": pt.address or "",
                      "icon": pt.icon, "color": pt.color} for pt in partners],
        "partner_types": list(Partner.TYPES),
    }
