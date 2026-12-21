"""Finance rules: manual income/expense entries and salary payments. The caller commits."""
from datetime import date

from app.extensions import db
from app.routes.business.finance.forms import salary_form
from app.models import Employee, SalaryPayment, Transaction
from app.models.business.finance import EXPENSE_CATEGORIES, INCOME_CATEGORIES, kind_for, money_in
from app.models.business.payroll import period_key, period_label, shift_period
from app.utils.money import fmt
from app.utils.tenant import for_business
from app.utils.timezones import business_today


class FinanceError(ValueError):
    pass


def record_money(user, kind, *, amount, category, description, party=None, occurred_on=None, useful_months=None,
                 covers_months=None, covers_from=None):
    """kind: "income" or "expense". covers_months / covers_from: an expense paid ahead (finance/depreciation.py)."""
    if kind not in ("income", "expense"):
        raise FinanceError("Unknown kind.")
    if amount <= 0:
        raise FinanceError("Enter an amount.")
    if category not in (INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES):
        raise FinanceError("Pick a category from the list.")
    kind = kind_for(kind, category)
    months, first = _paid_ahead(covers_months, covers_from) if kind == "expense" else (None, None)
    tx = Transaction(business_id=user.business_id, kind=kind, category=category, description=description, amount=amount,
                     party=party or None, occurred_on=occurred_on or business_today(), source="manual",
                     created_by_id=user.id, useful_months=months, covers_from=first)
    db.session.add(tx)
    db.session.flush()
    from app.routes.business.seen.services import auto_seen   # circular import
    auto_seen(user, "transaction", tx.id)
    return tx


EDITABLE_SOURCES = (None, "manual", "rental")     # typed in Finance; the rest is changed on its own page
EDITABLE_KINDS = ("income", "expense", "fin_in", "fin_out")


def _paid_ahead(covers_months, covers_from):
    """(months, first month) of an expense paid ahead; (None, None) when it covers one month."""
    if not covers_months or covers_months <= 1:
        return None, None
    if not covers_from:
        return covers_months, None
    try:
        y, m = (int(x) for x in str(covers_from).split("-")[:2])
        return covers_months, date(y, m, 1)
    except ValueError:
        raise FinanceError("Pick the first month it covers.")


def update_money(tx, *, amount, category, description, party=None, occurred_on, covers_months=None, covers_from=None):
    if tx.source not in EDITABLE_SOURCES or tx.kind not in EDITABLE_KINDS:
        raise FinanceError("This entry comes from another page — change it there.")
    direction = "income" if money_in(tx.kind) else "expense"
    if category not in (INCOME_CATEGORIES if direction == "income" else EXPENSE_CATEGORIES):
        raise FinanceError("Pick a category from the list.")
    if amount <= 0:
        raise FinanceError("Enter an amount.")
    tx.amount, tx.category, tx.description, tx.party, tx.occurred_on = amount, category, description, party or None, occurred_on
    tx.kind = kind_for(direction, category)
    tx.useful_months, tx.covers_from = (_paid_ahead(covers_months, covers_from) if tx.kind == "expense"
                                        else (None, None))
    return tx


def delete_money(tx):
    if tx.source not in EDITABLE_SOURCES:
        raise FinanceError("This entry comes from another page — delete it there.")
    from app.routes.business.seen.services import forget
    forget(tx.business_id, "transaction", tx.id)
    db.session.delete(tx)


def update_salary(payment, *, paid_on, bonus):
    """Fix the date or the bonus of a salary payment. The salary itself stays what it was."""
    bonus = bonus or 0
    if bonus < 0:
        raise FinanceError("The bonus can't be negative.")
    payment.bonus, payment.net, payment.paid_on = bonus, payment.basic + bonus, paid_on
    if payment.transaction is not None:
        payment.transaction.amount, payment.transaction.occurred_on = payment.net, paid_on
    return payment


def delete_salary(payment):
    """Undo a salary payment recorded by mistake (the month can then be paid again)."""
    from app.models import Notification
    from app.routes.business.seen.services import forget

    if payment.transaction is not None:
        db.session.delete(payment.transaction)
    Notification.query.filter_by(business_id=payment.business_id, key=f"salary:{payment.id}").delete(synchronize_session=False)
    forget(payment.business_id, "salary", payment.id)
    db.session.delete(payment)


def salary_paid_so_far(business_id, employee_id, period):
    """How much of the monthly salary (not counting bonuses) this person has been paid for this month."""
    return sum(p.basic or 0 for p in for_business(SalaryPayment, business_id).filter_by(employee_id=employee_id, period=period))


def fully_paid(business_id, period):
    """Ids of the people whose whole salary for that month is paid (parts added up)."""
    so_far = {}
    for p in for_business(SalaryPayment, business_id).filter_by(period=period):
        so_far[p.employee_id] = so_far.get(p.employee_id, 0) + (p.basic or 0)
    return {e.id for e in for_business(Employee, business_id).filter(Employee.id.in_(list(so_far) or [0]),
                                                                     Employee.status != "left")
            if so_far.get(e.id, 0) >= (e.salary or 0) > 0}


def salaried_count(business_id):
    """People who are paid a salary (current staff with a monthly salary): "3 of 5 paid" counts out of these, so
    someone without a salary, or who left, never keeps the month from looking fully paid."""
    return for_business(Employee, business_id).filter(Employee.status != "left", Employee.salary > 0).count()


def pay_salary(user, employee, *, period, paid_on, bonus=0, amount=None, paid_to=None):
    """Record a salary payment (SalaryPayment + a "salary" Transaction). `amount`: paid now (default: all that is
    left of the month's salary, never more); a bonus can go on top."""
    if employee.business_id != user.business_id:
        raise FinanceError("Team member not found.")
    if employee.status == "left":
        raise FinanceError(f"{employee.full_name} has left the business.")
    salary = employee.salary or 0
    if salary <= 0:
        raise FinanceError(f"{employee.full_name} has no monthly salary set.")
    bonus = bonus or 0
    if bonus < 0:
        raise FinanceError("The bonus can't be negative.")
    cur = user.business.currency
    so_far = salary_paid_so_far(user.business_id, employee.id, period)
    left = salary - so_far
    if left <= 0:
        raise FinanceError(f"{employee.full_name}'s salary for {period_label(period)} is already fully paid "
                           f"({fmt(salary, cur, True)}).")
    basic = left if amount is None else amount
    if basic <= 0:
        raise FinanceError("Write how much of the salary is paid now.")
    if basic > left:
        raise FinanceError(f"Only {fmt(left, cur, True)} of {employee.full_name}'s {period_label(period)} salary is left "
                           f"to pay ({fmt(so_far, cur, True)} of {fmt(salary, cur, True)} paid). Anything more goes in Bonus.")
    net = basic + bonus
    part = "" if (so_far == 0 and basic == salary) else f" (part: {fmt(so_far + basic, cur, True)} of {fmt(salary, cur, True)} paid)"

    # The description is the month it pays ("December 2026"): who it went to is in Paid to, and it is a salary
    label = period_label(period)
    tx = Transaction(
        business_id=user.business_id, kind="salary", category="Salaries",
        description=f"{label}{part}" + (f" — paid to {paid_to}" if paid_to else ""), amount=net,
        party=employee.full_name, occurred_on=paid_on,
        source="salary_payment", created_by_id=user.id,
    )
    db.session.add(tx)
    db.session.flush()
    payment = SalaryPayment(
        business_id=user.business_id, employee_id=employee.id, employee_name=employee.full_name, period=period,
        basic=basic, bonus=bonus or 0, net=net, paid_on=paid_on, transaction_id=tx.id, txn_no=tx.txn_no, created_by_id=user.id,
    )
    db.session.add(payment)
    db.session.flush()
    tx.source_id = payment.id

    from app.routes.business.notifications.services import salary_paid_alert  # here to avoid a circular import
    from app.routes.business.seen.services import auto_seen
    salary_paid_alert(payment, user.business.currency, paid_to=paid_to)
    auto_seen(user, "salary", payment.id)
    return payment


def payable_employees(business_id):
    return (for_business(Employee, business_id).filter(Employee.status != "left")
            .order_by(Employee.first_name, Employee.last_name).all())


def salary_modal_context(business_id, form=None, open_modal=False):
    """Everything the Pay salary pop-up needs (used by both Finance and Employees pages)."""
    employees = payable_employees(business_id)
    form = form or salary_form(employees, fresh=True)
    this = period_key(business_today())
    periods = [this, shift_period(this, -1), shift_period(this, 1)]
    from app.models import Business as _B
    from app.utils.money import major_number as _major

    _cur = db.session.get(_B, business_id).currency
    paid = {}                                    # {employee: {month: {"so_far": 50000, "last": "Dec 2, 2026"}}}
    for p in (for_business(SalaryPayment, business_id).filter(SalaryPayment.period.in_(periods))
              .order_by(SalaryPayment.paid_on).all()):
        row = paid.setdefault(str(p.employee_id), {}).setdefault(p.period, {"so_far": 0, "last": "", "times": 0})
        row["so_far"] += _major(p.basic or 0, _cur)
        row["last"] = f"{p.paid_on:%b} {p.paid_on.day}, {p.paid_on.year}"
        row["times"] += 1
    last = {}
    for p in (for_business(SalaryPayment, business_id).order_by(SalaryPayment.paid_on.desc(), SalaryPayment.id.desc())
              .limit(500).all()):
        last.setdefault(str(p.employee_id), f"{p.period_label} ({p.paid_on:%b} {p.paid_on.day})")
    from app.models import Business
    from app.utils.money import major_number

    currency = db.session.get(Business, business_id).currency          # the pop-up adds up in normal units (12.50)
    staff = [{"id": e.id, "name": e.full_name, "salary": major_number(e.salary, currency), "job": e.job_title,
              "last": last.get(str(e.id), "never")} for e in employees]
    from app.routes.business.documents.payments import salary_choices

    return {"salary_form": form, "salary_staff": staff, "salary_paid": paid, "salary_open": open_modal,
            "salary_payto": salary_choices(business_id)}
