"""Loans page: money lent and borrowed, with the New loan, Record a repayment and Delete pop-ups."""
from flask import flash, redirect, render_template, url_for
from flask_login import current_user

from app.routes.personal.accounts import services as accounts
from app.routes.personal.loans import bp
from app.routes.personal.loans import services
from app.routes.personal.loans.forms import LoanForm, RepayForm
from app.routes.personal.loans.services import LoanError
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required


def _back():
    return redirect(url_for("personal.loans.index"))


@bp.route("")
@personal_login_required
def index():
    rows = services.loan_rows(current_user)
    lent, owed = services.loan_totals(rows)
    return render_template("personal/loans/index.html", rows=rows, lent=lent, owed=owed,
                           accts=accounts.get_accounts(current_user))


@bp.route("/new", methods=["POST"])
@personal_login_required
def create():
    form = LoanForm()
    try:
        if not form.validate_on_submit():
            raise LoanError(first_error(form))
        flash(services.add_loan(current_user, **form.values()), "success")
    except LoanError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/<int:lid>/repaid", methods=["POST"])
@personal_login_required
def repay(lid):
    form = RepayForm()
    try:
        if not form.validate_on_submit():
            raise LoanError(first_error(form))
        flash(services.repay_loan(current_user, lid, account_id=form.account_id.data, on=form.date.data,
                                  amount=form.amount.data, close=form.close.data), "success")
    except LoanError as e:
        flash(str(e), "error")
    return _back()


@bp.route("/<int:lid>/delete", methods=["POST"])
@personal_login_required
def delete(lid):
    services.delete_loan(current_user, lid)
    flash("Loan deleted.", "success")
    return _back()
