"""Payment details: an administrator adds them for anyone, a manager for themselves or those below, others for
themselves. Owners and administrators see the whole number; saving needs the password and an emailed code."""
from datetime import timedelta

from flask import flash, redirect, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Employee, PaymentDetail, Role
from app.models.business.payment_detail import KINDS
from app.models.mixins import utcnow
from app.routes.business.documents import bp
from app.utils import confirm_code
from app.utils.audit import audit
from app.utils.confirm_code import ConfirmError
from app.utils.i18n import translate
from app.utils.permissions import require_role
from app.utils.secretbox import last_digits, open_sealed, seal
from app.utils.tenant import for_business

CODE_KIND = "paydet"


def _my_employee(user):
    return for_business(Employee, user.business_id).filter(Employee.user_id == user.id).first()


def _below_manager(e):
    """Someone a manager may add details for: staff, view only, or no sign-in (counts as staff)."""
    return e.user is None or not e.user.has_role(Role.MANAGER)


def owner_choices(user):
    """[(key, name)] the user may save details for: "biz", "e:<employee id>" or "u:<user id>"."""
    mine = _my_employee(user)
    me = (f"e:{mine.id}" if mine else f"u:{user.id}", translate("{name} (you)", name=user.full_name))
    if user.has_role(Role.ADMIN):
        people = for_business(Employee, user.business_id).filter(Employee.status != "left") \
            .order_by(Employee.first_name, Employee.last_name).all()
        return ([("biz", user.business.name)] + [me]
                + [(f"e:{e.id}", e.full_name) for e in people if not mine or e.id != mine.id])
    if user.has_role(Role.MANAGER):
        people = for_business(Employee, user.business_id).filter(Employee.status != "left") \
            .order_by(Employee.first_name, Employee.last_name).all()
        return [me] + [(f"e:{e.id}", e.full_name) for e in people if _below_manager(e) and (not mine or e.id != mine.id)]
    return [me]


def is_mine(user, row):
    return row.user_id == user.id or (row.employee is not None and row.employee.user_id == user.id)


def sees_whole(user, row):
    return user.has_role(Role.ADMIN) or is_mine(user, row)


def whose(row, business):
    if row.employee is not None:
        return row.employee.full_name
    if row.user is not None:
        return row.user.full_name
    return business.name


def visible_details(user):
    """The confirmed details this person may see listed: administrators all; a manager the business's, their own and
    those of the people below them; everyone else the business's and their own."""
    rows = for_business(PaymentDetail, user.business_id).filter(PaymentDetail.confirmed.is_(True)) \
        .order_by(PaymentDetail.id).all()
    if user.has_role(Role.ADMIN):
        return rows
    keep = []
    for r in rows:
        business_own = r.employee_id is None and r.user_id is None
        below = user.has_role(Role.MANAGER) and r.employee is not None and _below_manager(r.employee)
        if business_own or is_mine(user, r) or below:
            keep.append(r)
    return keep


def kinds_for(business_id):
    used = [k for (k,) in db.session.query(PaymentDetail.kind).filter(PaymentDetail.business_id == business_id,
                                                                     PaymentDetail.confirmed.is_(True)).distinct()]
    return KINDS + sorted({k for k in used if k not in KINDS}, key=str.lower)


def page_context(user):
    business = user.business
    rows = visible_details(user)
    shown = []
    for r in rows:
        whole = open_sealed(r.number_secret) if sees_whole(user, r) else None
        shown.append({"id": r.id, "whose": whose(r, business), "kind": r.kind, "shown": r.shown, "whole": whole,
                      "holder": r.holder or "", "added": r.created_at, "by": r.created_by.full_name if r.created_by else "",
                      "can_remove": user.has_role(Role.ADMIN) or is_mine(user, r), "business": r.employee_id is None and r.user_id is None})
    pending = confirm_code.pending(CODE_KIND, user.id)
    return {"pay_details": shown, "pay_owners": owner_choices(user), "pay_kinds": kinds_for(user.business_id),
            "pay_code_open": pending is not None and (pending.next_url or "").startswith("pay:")}


def salary_choices(business_id):
    """{employee id: [[detail id, "MoMo •••• 4821"], …]} for the Pay salary pop-up (never the whole number)."""
    out = {}
    for r in for_business(PaymentDetail, business_id).filter(PaymentDetail.confirmed.is_(True),
                                                             PaymentDetail.employee_id.isnot(None)).order_by(PaymentDetail.id):
        out.setdefault(str(r.employee_id), []).append([r.id, r.label])
    return out


def tell_owner(row, added):
    """Email the person the details are for (a notification too if they sign in): what was saved or removed, by whom —
    the kind and the last digits only. Nobody to tell for the business's own details, or when they did it themselves."""
    from app.models import Business
    from app.routes.business.notifications.services import notify
    from app.utils.mail import send_email

    user = row.user or (row.employee.user if row.employee is not None else None)
    address = (user.email if user is not None else None) or (row.employee.email if row.employee is not None else None)
    if (row.employee is None and row.user is None) or (user is not None and user.id == current_user.id):
        return
    name = row.employee.first_name if row.employee is not None else user.full_name.split(" ")[0]
    by = current_user.full_name
    if added:
        title = f"Payment details saved for you: {row.label}"
        intro = (f"Hi {name}, {by} saved payment details for you in {current_user.business.name}: your salary can be "
                 f"sent there. If they aren't right, tell an administrator.")
    else:
        title = f"Payment details removed: {row.label}"
        intro = f"Hi {name}, {by} removed these payment details of yours from {current_user.business.name}."
    rows = [("Type", row.kind), ("Number", row.shown)] + ([("Name on the account", row.holder)] if row.holder else []) \
        + [("By", by)]
    email = {"subject": title, "tone": "security", "intro": intro, "rows": rows, "button": None,
             "note": "Only you and the administrators can see the whole number."}
    key = f"paydet:{'add' if added else 'del'}:{row.id}"
    if user is not None:
        if not user.email and address:
            user.email = address
        notify(current_user.business_id, [user], kind="payment", key=key, title=title, body=f"{row.label} — {by}",
               email=email)
    elif address:                                           # no sign-in account: email only
        business = db.session.get(Business, current_user.business_id)
        content = dict(email, title=title, business=business)
        send_email(address, f"{business.name}: " + content.pop("subject"), **content)


def _back():
    return redirect(url_for("documents.index"))


@bp.route("/payment-details", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def add_payment_detail():
    """Step 1: whose, the kind, the number and the password → a code to the email of the person saving it."""
    owner = request.form.get("owner") or ""
    kind = " ".join((request.form.get("kind") or "").split())[:40]
    number = " ".join((request.form.get("number") or "").split())[:80]
    holder = " ".join((request.form.get("holder") or "").split())[:120]
    if owner not in dict(owner_choices(current_user)):
        flash("Choose whose payment details these are.", "error")
        return _back()
    if not kind:
        flash("Choose or type the kind: Bank, MoMo, e-Cash …", "error")
        return _back()
    if len(number) < 3:
        flash("Write the account number, phone number, email or username.", "error")
        return _back()
    try:
        confirm_code.check_password(current_user, request.form.get("password"), CODE_KIND)
    except ConfirmError as e:
        flash(str(e), "error")
        return _back()
    for_business(PaymentDetail, current_user.business_id).filter(           # never confirmed: forgotten after a day
        PaymentDetail.confirmed.is_(False), PaymentDetail.created_at < utcnow() - timedelta(days=1)).delete()
    row = PaymentDetail(business_id=current_user.business_id, kind=kind, number_secret=seal(number),
                        shown=last_digits(number), holder=holder or None, confirmed=False, created_by_id=current_user.id)
    if owner.startswith("e:"):
        row.employee_id = int(owner[2:])
    elif owner.startswith("u:"):
        row.user_id = int(owner[2:])
    db.session.add(row)
    db.session.commit()
    try:
        shown = confirm_code.send(CODE_KIND, current_user, f"pay:{row.id}", business=current_user.business,
                                  subject="Save payment details",
                                  intro=f"You are saving payment details ({row.label}) in {current_user.business.name}. "
                                        "To finish, enter this code:")
    except ConfirmError as e:
        db.session.delete(row)
        db.session.commit()
        flash(str(e), "error")
        return _back()
    flash(shown, "info")
    return _back()


@bp.route("/payment-details/code", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def confirm_payment_detail():
    """Step 2: the code from the email. Then the details are saved (confirmed)."""
    try:
        payload = confirm_code.check(CODE_KIND, current_user.id, request.form.get("code"))
    except ConfirmError as e:
        flash(str(e), "error")
        return _back()
    detail_id = int(payload[4:]) if payload.startswith("pay:") and payload[4:].isdigit() else 0
    row = for_business(PaymentDetail, current_user.business_id).filter(PaymentDetail.id == detail_id).first()
    if row is None:
        flash("These payment details have expired. Add them again.", "error")
        return _back()
    row.confirmed = True
    tell_owner(row, added=True)
    audit("payment_detail.add", f"{row.label} for {whose(row, current_user.business)}")
    db.session.commit()
    flash(f"Saved: {row.label} for {whose(row, current_user.business)}.", "success")
    return _back()


@bp.route("/payment-details/cancel", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def cancel_payment_detail():
    confirm_code.cancel()
    return _back()


@bp.route("/payment-details/<int:detail_id>/delete", methods=["POST"])
@require_role(Role.VIEW_ONLY)
def delete_payment_detail(detail_id):
    row = for_business(PaymentDetail, current_user.business_id).filter(PaymentDetail.id == detail_id).first_or_404()
    if not (current_user.has_role(Role.ADMIN) or is_mine(current_user, row)):
        flash("Only its owner or an administrator can remove it.", "error")
        return _back()
    label, who = row.label, whose(row, current_user.business)
    tell_owner(row, added=False)
    db.session.delete(row)
    audit("payment_detail.delete", f"{label} for {who}")
    db.session.commit()
    flash(f"Removed: {label} for {who}.", "success")
    return _back()
