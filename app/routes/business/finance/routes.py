"""Finance: transactions, Record income, Record expense, Pay salary, and Edit / Delete (administrators)."""

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.routes.business.finance import bp
from app.routes.business.finance.owners import owner_money_context
from app.routes.business.finance.capacity import loss_capacity, settings_for
from app.routes.business.finance.page import KINDS, FinancePage
from app.routes.business.finance.forms import CashForm, SalaryEditForm, money_edit_form, money_form, salary_form
from app.routes.business.finance.services import (FinanceError, delete_money, delete_salary, pay_salary, payable_employees, record_money, salary_modal_context, update_money, update_salary)
from app.routes.business.seen.services import marks, tx_key
from app.models import Employee, FinanceSettings, RentalItem, Role, SalaryPayment, Transaction
from app.routes.business.rentals import services as rentals
from app.routes.business.rentals.forms import RentalMoneyForm
from app.models.business.finance import EXPENSE_CATEGORIES, INCOME_CATEGORIES, KIND_LABELS
from app.models.mixins import utcnow
from app.routes.business.notifications.services import sync_alerts
from app.utils.audit import audit
from app.utils.periods import DAY_PERIODS
from app.utils.permissions import require_role
from app.utils.tenant import get_scoped_or_404, scoped
from app.utils.money import fmt

SOURCES = {"sale": "from Orders", "stock_movement": "from Stock", "salary_payment": "Payroll", "rental": "Rental",
           "rental_purchase": "Property, from Stock", "sale_payment": "Payment for an order",
           "owner": "Owner, confirmed on both sides", "production": "Production costs, from Manufacture",
           "sale_return": "Return, from Orders", "purchase_return": "Return, from Stock",
           "depreciation": "Written each month, from Stock › Property"}
# where each kind of automatic entry is changed
SOURCE_PAGES = {"sale": ("sales.index", "Orders"), "stock_movement": ("stock.index", "Stock"),
                "rental_purchase": ("stock.index", "Stock"), "sale_payment": ("sales.index", "Orders"),
                "production": ("manufacture.index", "Manufacture"), "sale_return": ("sales.index", "Orders"),
                "purchase_return": ("stock.index", "Stock"), "depreciation": ("stock.index", "Stock")}


def _cash_form():
    """The cash pop-up, filled with what was saved last time (cash shown as it stands today)."""
    s = settings_for(current_user.business_id)
    form = CashForm(formdata=None)
    if s:
        cap = loss_capacity(current_user.business_id)
        form.cash_on_hand.data, form.debts.data = cap["cash"], cap["debts"]
        form.reserve_months.data, form.target_months.data = s.reserve_months, s.target_months
    else:
        form.cash_on_hand.data, form.debts.data = None, 0
        form.reserve_months.data, form.target_months.data = FinanceSettings.DEFAULT_RESERVE_MONTHS, FinanceSettings.DEFAULT_TARGET_MONTHS
    return form


def _render(income_form=None, expense_form=None, salary_ctx=None, open_modal=None, status=200, cash_form=None,
            edit_form=None, edit_tx=None, pay_form=None, edit_payment=None, rental_form=None):
    page = FinancePage(current_user, period=request.args.get("period"), kind=request.args.get("kind"),
                       search_text=request.args.get("q"), unseen=request.args.get("seen") == "no")
    transactions = page.listed_transactions
    ctx = salary_ctx or salary_modal_context(current_user.business_id)
    rental_items, rental_stats = rentals.overview(current_user.business_id)
    return render_template(
        "business/finance/index.html",
        page_title="Finance",
        page_detail=f"Income, expenses and salaries · {page.period_text}",
        period=page.period, periods=DAY_PERIODS, period_name=dict(DAY_PERIODS)[page.period], period_text=page.period_text,
        kind=page.kind, kinds=KINDS, query_text=page.search_text, close_match=page.close_match, unseen=page.unseen, unseen_count=page.unseen_count,
        totals=page.totals, net=page.net_cash_flow, counts=page.count_by_kind,
        money_in_total=page.money_in_total, money_out_total=page.money_out_total, kind_labels=KIND_LABELS,
        money_in=page.money_in, money_out=page.money_out,
        pl=page.profit_and_loss,
        cap=page.loss_we_can_afford,
        cash_form=cash_form or _cash_form(),
        product_profit=page.profit_of_each_product,
        transactions=transactions, sources=SOURCES, source_pages=SOURCE_PAGES,
        employees_count=page.salaried_staff, paid_this_month=page.staff_paid_this_month,
        this_month_label=page.this_month_label,
        income_form=income_form or money_form("income", fresh=True),
        expense_form=expense_form or money_form("expense", fresh=True),
        open_modal=open_modal,
        is_admin=page.is_admin,   # managers: see everything else, add expenses and rental money only
        tx_key=tx_key,
        seen=marks(current_user.business_id, [tx_key(t) for t in transactions]),
        payments={p.id: p for p in scoped(SalaryPayment).filter(SalaryPayment.id.in_(
            [t.source_id for t in transactions if t.source == "salary_payment" and t.source_id]))},
        edit_form=edit_form or money_edit_form(fresh=True),
        edit_tx=edit_tx,
        pay_form=pay_form or SalaryEditForm(formdata=None, prefix="pay"),
        edit_payment=edit_payment,
        categories={"income": INCOME_CATEGORIES, "expense": EXPENSE_CATEGORIES},
        rental_items=rental_items,
        # the pop-up shows the chosen item's rent and how much of its cost has come back
        rental_json={i.id: {"active": i.is_active, "rate": f"{fmt(i.rate, current_user.business.currency)} {i.rate_label}",
                            "pct": rental_stats[i.id]["paid_pct"] if i.cost > 0 else None,
                            "paid_back": rental_stats[i.id]["paid_back"]} for i in rental_items},
        rental_form=rental_form or RentalMoneyForm(formdata=None, prefix="rental", items=rental_items),
        **owner_money_context(current_user.business),
        **ctx,
    ), status


@bp.route("/")
@require_role(Role.MANAGER)          # managers see the page (not the cash), record expenses and rental money
def index():
    return _render()


def _record(kind):
    form = money_form(kind)
    if form.validate_on_submit():
        tx = record_money(
            current_user, kind, amount=form.amount.data, category=form.category.data, description=form.description.data,
            party=form.party.data, occurred_on=form.occurred_on.data, useful_months=form.useful_months.data,
            covers_months=form.covers_months.data, covers_from=form.covers_from.data,
        )
        audit(f"{kind}_recorded", f"{tx.description} {tx.amount}")
        sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
        db.session.commit()
        flash(f"{KIND_LABELS.get(tx.kind, 'Entry')} saved — {fmt(tx.amount, current_user.business.currency, True)}.", "success")
        return redirect(url_for("finance.index", **{k: v for k, v in request.args.items() if k in ("period", "kind")}))
    forms = {"income_form": form} if kind == "income" else {"expense_form": form}
    return _render(open_modal=f"{kind}Modal", status=422, **forms)


@bp.route("/rental", methods=["POST"])
@require_role(Role.MANAGER)
def add_rental():
    """Rent received for a rental item, or money spent on it. The items themselves are on the Stock page."""
    items = rentals.overview(current_user.business_id)[0]
    form = RentalMoneyForm(prefix="rental", items=items)
    if form.validate_on_submit():
        item = get_scoped_or_404(RentalItem, int(form.item_id.data))
        try:
            tx = rentals.record_money(current_user, item, kind=form.kind.data, amount=form.amount.data,
                                      occurred_on=form.occurred_on.data, category=form.category.data,
                                      note=form.note.data)
        except rentals.RentalError as e:
            db.session.rollback()
            target = getattr(form, e.field or "amount", form.amount)
            target.errors = list(target.errors) + [str(e)]
        else:
            audit(f"rental_{tx.kind}", f"{tx.description} {tx.amount}")
            paid_now = tx.kind == "income" and item.breakeven_on == tx.occurred_on and item.cost > 0
            db.session.commit()
            flash(f"{'Rent' if tx.kind == 'income' else 'Expense'} saved for {item.name} — "
                  f"{fmt(tx.amount, current_user.business.currency, True)}." + (f" {item.name} has paid for itself!" if paid_now else ""),
                  "success")
            return redirect(url_for("finance.index", **{k: v for k, v in request.args.items() if k in ("period", "kind")}))
    return _render(rental_form=form, open_modal="rentalModal", status=422)


@bp.route("/income", methods=["POST"])
@require_role(Role.ADMIN)
def add_income():
    return _record("income")


@bp.route("/expense", methods=["POST"])
@require_role(Role.MANAGER)
def add_expense():
    return _record("expense")


@bp.route("/salary", methods=["POST"])
@require_role(Role.ADMIN)
def pay():
    form = salary_form(payable_employees(current_user.business_id))
    if form.validate_on_submit():
        employee = get_scoped_or_404(Employee, form.employee_id.data)
        from app.models import PaymentDetail

        pay_to = request.form.get("pay_to") or ""
        detail = (scoped(PaymentDetail).filter(PaymentDetail.id == int(pay_to), PaymentDetail.employee_id == employee.id,
                                               PaymentDetail.confirmed.is_(True)).first() if pay_to.isdigit() else None)
        try:
            payment = pay_salary(
                current_user, employee, period=form.period.data, paid_on=form.paid_on.data, bonus=form.bonus.data or 0,
                amount=form.amount.data if (form.amount.raw_data or [""])[0].strip() else None,   # empty: all that is left
                paid_to=detail.label if detail else None,                                       # "MoMo •••• 4821"
            )
        except FinanceError as exc:
            db.session.rollback()
            form.amount.errors = list(form.amount.errors) + [str(exc)]
        else:
            audit("salary_paid", f"{payment.employee_name} {payment.period} {payment.net}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            flash(f"Paid {payment.employee_name} — {fmt(payment.net, current_user.business.currency, True)} for {payment.period_label}.", "success")
            target = "employees.index" if request.form.get("return_to") == "employees" else "finance.index"
            return redirect(url_for(target))
    ctx = salary_modal_context(current_user.business_id, form=form, open_modal=True)
    if request.form.get("return_to") == "employees":
        from app.routes.business.employees.routes import render_with_salary_error
        return render_with_salary_error(ctx)
    return _render(salary_ctx=ctx, open_modal="salaryModal", status=422)


@bp.route("/cash", methods=["POST"])
@require_role(Role.ADMIN)
def set_cash():
    """Save the cash counted today, what is owed, and the safety rules."""
    form = CashForm()
    if not form.validate_on_submit():
        return _render(cash_form=form, open_modal="cashModal", status=422)
    s = settings_for(current_user.business_id) or FinanceSettings(business_id=current_user.business_id)
    s.cash_on_hand, s.debts = form.cash_on_hand.data, form.debts.data or 0
    s.reserve_months, s.target_months = form.reserve_months.data, form.target_months.data
    s.cash_set_at, s.updated_by_id = utcnow(), current_user.id
    db.session.add(s)
    audit("finance.cash", f"cash {fmt(s.cash_on_hand, current_user.business.currency)}, owed {fmt(s.debts, current_user.business.currency)}, reserve {s.reserve_months} mo, target {s.target_months} mo")
    db.session.commit()
    flash("Cash position saved", "success")
    return redirect(url_for("finance.index", period=request.args.get("period") or None))


def _back():
    return redirect(url_for("finance.index", **{k: v for k, v in request.args.items() if k in ("period", "kind", "q")}))


@bp.route("/entries/<int:tx_id>/edit", methods=["POST"])
@require_role(Role.ADMIN)
def edit_entry(tx_id):
    tx = get_scoped_or_404(Transaction, tx_id)
    form = money_edit_form()
    if form.validate_on_submit():
        try:
            update_money(tx, amount=form.amount.data, category=form.category.data, description=form.description.data,
                         party=form.party.data, occurred_on=form.occurred_on.data,
                         covers_months=form.covers_months.data, covers_from=form.covers_from.data)
            rentals.item_changed(tx)          # a rental's break-even may move
        except FinanceError as exc:
            db.session.rollback()
            tx = get_scoped_or_404(Transaction, tx_id)
            form.category.errors = list(form.category.errors) + [str(exc)]
        else:
            audit(f"{tx.kind}_edited", f"{tx.description} {tx.amount}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            flash(f"{tx.kind.capitalize()} updated — {fmt(tx.amount, current_user.business.currency, True)}.", "success")
            return _back()
    return _render(edit_form=form, edit_tx=tx, open_modal="entryModal", status=422)


@bp.route("/entries/<int:tx_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete_entry(tx_id):
    tx = get_scoped_or_404(Transaction, tx_id)
    what = f"{tx.kind.capitalize()} “{tx.description}”"
    try:
        from app.utils import history

        history.forget("transaction", tx.id)              # its proof files go with it
        delete_money(tx)
        rentals.item_changed(tx)
    except FinanceError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back()
    audit("entry_deleted", what)
    sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
    db.session.commit()
    flash(f"{what} deleted.", "success")
    return _back()


@bp.route("/salaries/<int:payment_id>/edit", methods=["POST"])
@require_role(Role.ADMIN)
def edit_salary(payment_id):
    payment = get_scoped_or_404(SalaryPayment, payment_id)
    form = SalaryEditForm(prefix="pay")
    if form.validate_on_submit():
        try:
            update_salary(payment, paid_on=form.paid_on.data, bonus=form.bonus.data)
        except FinanceError as exc:
            db.session.rollback()
            payment = get_scoped_or_404(SalaryPayment, payment_id)
            form.bonus.errors = list(form.bonus.errors) + [str(exc)]
        else:
            audit("salary_edited", f"{payment.employee_name} {payment.period} {payment.net}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            flash(f"Salary payment to {payment.employee_name} updated — {fmt(payment.net, current_user.business.currency, True)}.", "success")
            return _back()
    return _render(pay_form=form, edit_payment=payment, open_modal="payEditModal", status=422)


@bp.route("/salaries/<int:payment_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete_salary_route(payment_id):
    payment = get_scoped_or_404(SalaryPayment, payment_id)
    what = f"{payment.employee_name}'s {payment.period_label} salary"
    delete_salary(payment)
    audit("salary_deleted", what)
    sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
    db.session.commit()
    flash(f"{what} was removed — it can be paid again.", "success")
    return _back()
