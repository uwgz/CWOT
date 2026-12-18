"""Employees: list, Add employee (login created automatically), Edit (administrators), Change username, Reset password, Status."""
import re
import unicodedata
from collections import Counter

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app.routes.business.employees import bp
from app.routes.business.employees.forms import EmployeeForm, UsernameForm
from app.extensions import db
from app.routes.business.finance.services import salary_modal_context
from app.routes.business.notifications.services import new_password_alert, welcome_alert
from app.models import Employee, OwnerLink, Role, Sale, SalaryPayment, User
from app.utils.audit import audit
from app.utils.mail import results as mail_results
from app.utils.refs import employee_or_404
from app.utils.permissions import require_role
from app.utils.security import generate_temp_password
from app.utils.tenant import scoped
from app.utils.money import fmt
from app.utils.money import major_number
from app.utils.timezones import DEFAULT, choices, valid

ACCESS_DESCRIPTIONS = {
    Role.STAFF: "Staff — records orders, sees stock",
    Role.MANAGER: "Manager — adds team members, buys stock",
    Role.ADMIN: "Administrator — everything, incl. finance",
    Role.VIEW_ONLY: "View only — org chart and notes",
    Role.AUDITOR: "Auditor — only the audit jobs",
}


def _access_choices():
    """You can only give access up to your own level."""
    return [(key, ACCESS_DESCRIPTIONS[key]) for key, _ in Role.CHOICES if current_user.has_role(key) and _allowed_here(key)]


def _allowed_here(role):
    """Administrators are the company's, for every branch: a branch has managers, staff and view-only people.
    Only administrators make auditors (audits show stock value and cash)."""
    if role == Role.AUDITOR:
        return current_user.has_role(Role.ADMIN)
    return role != Role.ADMIN or not current_user.business.is_branch


def _form(fresh=False):
    form = EmployeeForm(formdata=None) if fresh else EmployeeForm()
    form.access.choices = _access_choices()
    if fresh:
        form.access.data = Role.STAFF
    return form


def _can_manage(employee):
    """You can change the login of people at or below your own level, but not your own here."""
    user = employee.user
    return (user is not None and user.id != current_user.id and current_user.has_role(user.role)
            and (user.role != Role.AUDITOR or current_user.has_role(Role.ADMIN)))


def _can_change_status(employee):
    """Managers set the status of people at or below their level (never their own)."""
    if employee.user is None:
        return True
    return _can_manage(employee)


STATUSES = {"active": "Active", "inactive": "Inactive", "left": "Left"}


def set_status(employee, status):
    """active · inactive (sign-in off) · left (sign-in off, off the payroll and org chart). ValueError if refused."""
    if status not in STATUSES:
        raise ValueError("Pick a status.")
    user = employee.user
    if status == "inactive" and user is None:
        raise ValueError(f"{employee.full_name} has no sign-in account to switch off.")
    # Keep at least one administrator who can sign in
    if user is not None and user.role == Role.ADMIN and status != "active":
        others = [u for u in scoped(User).filter(User.id != user.id, User.is_active_account.is_(True))
                  if u.role == Role.ADMIN]
        if not others:
            raise ValueError("The business needs at least one active administrator.")

    if status == "left" and employee.status != "left":
        # Their team now reports to their own manager (or the top of the chart)
        for report in scoped(Employee).filter(Employee.manager_id == employee.id):
            report.manager_id = employee.manager_id
        employee.manager_id = None
    employee.status = "left" if status == "left" else "active"
    if user is not None:
        user.is_active_account = status == "active"


def suggest_username(business_id, first, last):
    """'Marie', 'Uwera' -> 'marie.uwera' (or marie.uwera2, 3 … if taken in this business)."""

    def slug(s):
        s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]", "", s.lower())

    base = ".".join(p for p in (slug(first), slug(last)) if p) or "user"
    base = base[:56].ljust(3, "0")
    from app.models import Business
    from app.utils.branch_access import family_ids
    ids = family_ids(db.session.get(Business, business_id))              # one username per person, in every branch
    taken = {u for (u,) in User.query.filter(User.business_id.in_(ids), User.username.like(base + "%")).with_entities(User.username)}
    candidate, n = base, 1
    while candidate in taken:
        n += 1
        candidate = f"{base}{n}"
    return candidate


def _edit_form(fresh=False):
    form = EmployeeForm(formdata=None, prefix="edit") if fresh else EmployeeForm(prefix="edit")
    form.access.choices = [(key, ACCESS_DESCRIPTIONS[key]) for key, _ in Role.CHOICES if _allowed_here(key)]
    return form


def employee_data(e):
    """What the Edit pop-up needs for one person."""
    return {
        "action": url_for("employees.edit", ref=e.ref), "name": e.full_name,
        "first_name": e.first_name, "last_name": e.last_name, "email": e.email or "", "phone": e.phone or "",
        "job_title": e.job_title, "start_date": e.start_date.isoformat() if e.start_date else "", "salary": major_number(e.salary, current_user.business.currency),
        "access": e.user.role if e.user else "", "has_login": e.user is not None,
        "self": e.user is not None and e.user.id == current_user.id,
        "delete": url_for("employees.delete", ref=e.ref),
    }


def _render(form=None, open_modal=None, credentials=None, status=200, salary_ctx=None, username_form=None, edit_employee=None,
            edit_form=None, editing=None):
    employees = scoped(Employee).order_by(Employee.first_name, Employee.last_name).all()
    employees.sort(key=lambda e: e.status == "left")          # people who left go to the bottom
    current = [e for e in employees if e.status != "left"]
    jobs = Counter(e.job_title for e in current)

    # Paying salaries is a Finance action, so only administrators get the Pay buttons here.
    can_pay = current_user.has_role(Role.ADMIN)
    salary = (salary_ctx or salary_modal_context(current_user.business_id)) if can_pay else {}
    recent_payments = (scoped(SalaryPayment).order_by(SalaryPayment.paid_on.desc(), SalaryPayment.id.desc()).limit(5).all()
                       if can_pay else [])
    return render_template(
        "business/employees/index.html",
        page_title="Team",
        page_detail="1 person" if len(current) == 1 else f"{len(current)} people",
        employees=employees,
        jobs=jobs.most_common(6),
        payroll=sum(e.salary for e in current),
        invited=sum(1 for e in employees if e.display_status == "Invited"),
        form=form or _form(fresh=True),
        username_form=username_form or UsernameForm(formdata=None),
        edit_employee=edit_employee,
        open_modal=open_modal,
        credentials=credentials,
        can_manage=_can_manage,
        can_change_status=_can_change_status,
        can_pay=can_pay,
        is_admin=current_user.has_role(Role.ADMIN),
        employee_data=employee_data,
        edit_form=edit_form or _edit_form(fresh=True),
        editing=editing,
        recent_payments=recent_payments,
        zones=choices(),
        zone_default=current_user.business.timezone or DEFAULT,
        **salary,
    ), status


def render_with_salary_error(salary_ctx):
    """Called by Finance when a Pay salary started on this page has a problem: show it here, pop-up open."""
    return _render(salary_ctx=salary_ctx, status=422)


@bp.route("/")
@require_role(Role.MANAGER)
def index():
    return _render()


def email_taken(business_id, email, except_employee=None):
    email = (email or "").lower()
    if not email:
        return False
    users = scoped(User).filter(db.func.lower(User.email) == email)
    people = scoped(Employee).filter(db.func.lower(Employee.email) == email)
    if except_employee is not None:
        people = people.filter(Employee.id != except_employee.id)
        if except_employee.user_id:
            users = users.filter(User.id != except_employee.user_id)
    return users.first() is not None or people.first() is not None


@bp.route("/new", methods=["POST"])
@require_role(Role.MANAGER)
def create():
    form = _form()
    valid = form.validate_on_submit()
    if valid and email_taken(current_user.business_id, form.email.data):
        form.email.errors.append("Someone in this business already uses this email")
        valid = False
    if not valid:
        return _render(form, open_modal="employeeModal", status=422)

    business = current_user.business
    from app.utils import branch_access
    other = branch_access.person_by_email(business, form.email.data)
    if other is not None:                     # already works in another branch: same person, same sign-in
        return _link_person(form, other)
    password = generate_temp_password()
    try:
        user = User.create(
            business, suggest_username(business.id, form.first_name.data, form.last_name.data),
            f"{form.first_name.data} {form.last_name.data}", password,
            role=form.access.data, email=form.email.data, must_change_password=True,
        )
        user.phone = form.phone.data or None
        employee = Employee(
            business_id=business.id, user_id=user.id, first_name=form.first_name.data, last_name=form.last_name.data,
            email=form.email.data, phone=form.phone.data or None, job_title=form.job_title.data,
            start_date=form.start_date.data, salary=form.salary.data or 0,
        )
        db.session.add(employee)
        audit("employee_created", f"{employee.full_name} (@{user.username}, {user.role_label})")
        welcome_alert(user, password)                 # sign-in details by email + a welcome notification
        db.session.commit()
    except (ValueError, IntegrityError):
        db.session.rollback()
        form.first_name.errors.append("Couldn't create a login for this name. Please try again.")
        return _render(form, open_modal="employeeModal", status=422)

    return _render(credentials={
        "title": f"{employee.full_name} has been added",
        "name": employee.full_name,
        "username": user.username,
        "password": password,
        "access": user.role_label,
        "mail": (mail_results() or [None])[-1],
    })


def _link_person(form, account):
    """Someone who works in another branch of this business now works here too, with the role chosen here."""
    from app.utils import branch_access

    business = current_user.business
    user = branch_access.link(account, business, form.access.data)
    employee = Employee(
        business_id=business.id, user_id=user.id, first_name=form.first_name.data, last_name=form.last_name.data,
        email=form.email.data, phone=form.phone.data or None, job_title=form.job_title.data,
        start_date=form.start_date.data, salary=form.salary.data or 0,
    )
    db.session.add(employee)
    audit("employee_linked", f"{employee.full_name} (@{user.username}, {user.role_label})")
    db.session.commit()
    flash(f"{employee.full_name} already works in another branch: they now work here too, as {user.role_label}. "
          f"They sign in as before (username {user.username}) and choose the branch.", "success")
    return redirect(url_for("employees.index"))


@bp.route("/<ref>/username", methods=["POST"])
@require_role(Role.MANAGER)
def change_username(ref):
    employee = employee_or_404(ref)
    if not _can_manage(employee):
        abort(403)
    form = UsernameForm()
    if form.validate_on_submit():
        new = form.username.data
        if new != employee.user.username and scoped(User).filter(User.username == new).first():
            form.username.errors.append("This username is already taken")
        else:
            old = employee.user.username
            employee.user.username = new
            audit("username_changed", f"@{old} -> @{new}")
            db.session.commit()
            flash(f"{employee.full_name} now signs in as {new}.", "success")
            return redirect(url_for("employees.index"))
    return _render(username_form=form, edit_employee=employee, open_modal="usernameModal", status=422)


@bp.route("/<ref>/reset-password", methods=["POST"])
@require_role(Role.MANAGER)
def reset_password(ref):
    employee = employee_or_404(ref)
    if not _can_manage(employee):
        abort(403)
    user = employee.user
    password = generate_temp_password()
    user.set_password(password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    audit("password_reset", f"@{user.username}")
    new_password_alert(user, password, by=f"{current_user.full_name} ({current_user.role_label.lower()})")
    db.session.commit()
    return _render(credentials={
        "title": f"New temporary password for {employee.full_name}",
        "name": employee.full_name,
        "username": user.username,
        "password": password,
        "access": user.role_label,
        "mail": (mail_results() or [None])[-1],
    })


@bp.route("/<ref>/timezone", methods=["POST"])
@require_role(Role.MANAGER)
def change_timezone(ref):
    """The time zone their day and their 10 PM work-report reminder are counted in (empty = the business's)."""
    employee = employee_or_404(ref)
    if not _can_manage(employee):
        abort(403)
    name = (request.form.get("timezone") or "").strip()
    if name and not valid(name):
        flash("Choose a time zone from the list.", "error")
        return redirect(url_for("employees.index"))
    employee.user.timezone = name or None
    audit("timezone_changed", f"{employee.full_name}: {name or 'business time zone'}")
    db.session.commit()
    flash(f"{employee.full_name}'s time zone is saved.", "success")
    return redirect(url_for("employees.index"))


@bp.route("/<ref>/offline", methods=["POST"])
@require_role(Role.ADMIN)
def offline_permission(ref):
    """Businesses that work online and offline: let a manager or a staff member take the business offline (desktop
    app), or not. Administrators always may, once working offline is on (app/utils/offline_lock.py)."""
    employee = employee_or_404(ref)
    user = employee.user
    if not current_user.business.offline_mode or user is None or user.role not in (Role.MANAGER, Role.STAFF):
        abort(404)
    user.can_work_offline = request.form.get("allow") == "1" or None
    audit("offline_permission", f"{employee.full_name}: {'may' if user.can_work_offline else 'may not'} work offline")
    db.session.commit()
    flash(f"{employee.full_name} {'may now work offline in the desktop app' if user.can_work_offline else 'may no longer work offline'}.",
          "success")
    if request.form.get("next") == "settings":
        return redirect(url_for("settings.index") + "#offline")
    return redirect(url_for("employees.index"))


@bp.route("/<ref>/status", methods=["POST"])
@require_role(Role.MANAGER)
def change_status(ref):
    employee = employee_or_404(ref)
    if not _can_change_status(employee):
        abort(403)
    status = request.form.get("status", "")
    try:
        set_status(employee, status)
    except ValueError as e:
        flash(str(e), "error")
        return redirect(url_for("employees.index"))
    audit("employee_status", f"{employee.full_name}: {STATUSES[status]}")
    db.session.commit()
    flash({"active": f"{employee.full_name} is active and can sign in",
           "inactive": f"{employee.full_name} can no longer sign in (still on the staff list)",
           "left": f"{employee.full_name} is marked as left"}[status], "success")
    return redirect(url_for("employees.index"))


def update_employee(employee, form):
    """Save the Edit pop-up. Raises ValueError with a message if a rule is broken."""
    user = employee.user
    new_role = form.access.data
    if user is not None and new_role != user.role:
        if user.id == current_user.id:
            raise ValueError("You can't change your own access level.")
        if user.role == Role.ADMIN and user.is_active_account:
            others = [u for u in scoped(User).filter(User.id != user.id, User.is_active_account.is_(True)) if u.role == Role.ADMIN]
            if not others:
                raise ValueError("The business needs at least one active administrator.")
    employee.first_name, employee.last_name = form.first_name.data, form.last_name.data
    OwnerLink.query.filter_by(employee_id=employee.id).update({"person_name": employee.full_name[:120]})
    employee.email, employee.phone = form.email.data, form.phone.data or None
    employee.job_title, employee.start_date, employee.salary = form.job_title.data, form.start_date.data, form.salary.data or 0
    if user is not None:
        user.full_name = employee.full_name
        user.email, user.phone = employee.email, employee.phone
        user.role = new_role


@bp.route("/<ref>/edit", methods=["POST"])
@require_role(Role.ADMIN)
def edit(ref):
    employee = employee_or_404(ref)
    form = _edit_form()
    valid = form.validate_on_submit()
    if valid and email_taken(current_user.business_id, form.email.data, except_employee=employee):
        form.email.errors.append("Someone else in this business already uses this email")
        valid = False
    if valid:
        old_salary = employee.salary
        try:
            update_employee(employee, form)
        except ValueError as e:
            form.access.errors.append(str(e))
        else:
            cur = current_user.business.currency
            change = f", salary {fmt(old_salary, cur)} -> {fmt(employee.salary, cur)}" if old_salary != employee.salary else ""
            audit("employee_edited", f"{employee.full_name}{change}")
            db.session.commit()
            flash(f"{employee.full_name} updated.", "success")
            return redirect(url_for("employees.index"))
    return _render(edit_form=form, editing=employee_data(employee), open_modal="editEmployeeModal", status=422)


def _their_records(user):
    """What a sign-in account recorded that should keep its author: sales, stock, money, salaries, documents and
    work reports. Empty when there is none."""
    from app.models import BusinessDocument, StockMovement, StockTransfer, Transaction, WorkReport

    checks = (("sales", Sale.created_by_id), ("stock changes", StockMovement.user_id),
              ("stock moves", StockTransfer.user_id), ("Finance entries", Transaction.created_by_id),
              ("salary payments", SalaryPayment.created_by_id), ("documents", BusinessDocument.uploaded_by_id),
              ("work reports", WorkReport.user_id))
    return [name for name, col in checks if scoped(col.class_).filter(col == user.id).first() is not None]


@bp.route("/<ref>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete(ref):
    """Remove someone added by mistake, with their sign-in account. Someone who recorded anything is marked as Left
    instead, so every sale, payment and report keeps the name of who did it."""
    employee = employee_or_404(ref)
    user, name = employee.user, employee.full_name
    if user is not None and user.id == current_user.id:
        flash("You can't delete yourself.", "error")
        return redirect(url_for("employees.index"))
    if user is not None and user.role == Role.ADMIN and user.is_active_account:
        others = [u for u in scoped(User).filter(User.id != user.id, User.is_active_account.is_(True)) if u.role == Role.ADMIN]
        if not others:
            flash("The business needs at least one active administrator.", "error")
            return redirect(url_for("employees.index"))
    records = _their_records(user) if user is not None else []
    if records:
        flash(f"{name} has records in the books ({', '.join(records)}), so they can't be deleted. "
              "Use Status → Left instead: they can no longer sign in, and the records keep their name.", "error")
        return redirect(url_for("employees.index"))
    for report in scoped(Employee).filter(Employee.manager_id == employee.id):     # their team moves up one level
        report.manager_id = employee.manager_id
    if user is not None:
        from app.models import Notification
        from app.models.business.work_report import form_people

        Notification.query.filter_by(user_id=user.id).delete(synchronize_session=False)
        db.session.execute(form_people.delete().where(form_people.c.user_id == user.id))
        employee.user = None
        db.session.flush()
        from app.utils.branch_access import before_delete
        before_delete(user)                     # their row in another branch takes over signing in
        db.session.delete(user)
    db.session.delete(employee)
    audit("employee_deleted", name)
    db.session.commit()
    flash(f"{name} is deleted.", "success")
    return redirect(url_for("employees.index"))
