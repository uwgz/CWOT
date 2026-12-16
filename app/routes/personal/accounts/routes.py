"""Accounts page: the list with balances, and the Add / Edit / Delete account pop-ups."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.models import PersonalAccount
from app.routes.personal.accounts import bp
from app.routes.personal.accounts import services
from app.routes.personal.accounts.forms import AccountForm
from app.routes.personal.accounts.services import AccountError
from app.routes.personal.dashboard import services as dashboard
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required


def _back():
    return redirect(url_for("personal.accounts.index"))


def _own_account_or_404(acct_id):
    return PersonalAccount.query.filter_by(id=acct_id, user_id=current_user.id).first_or_404()


@bp.route("")
@personal_login_required
def index():
    from app.routes.personal.accounts.owners import businesses_context


    from app.utils import fx

    used = fx.used_by(current_user)
    return render_template("personal/accounts/index.html", s=dashboard.summary(current_user),
                           fx=used, fx_report=fx.report_link(current_user, used),
                           **businesses_context(current_user))


def _stake_of(acct):
    """The business this account is the stake in (while linked), or None."""
    from app.models import OwnerLink

    link = OwnerLink.query.filter_by(account_id=acct.id, person_id=current_user.id, status="active").first()
    return link.business.name if link else None


@bp.route("/new", methods=["POST"])
@personal_login_required
def create():
    form = AccountForm()
    try:
        if not form.validate_on_submit():
            raise AccountError(first_error(form))
        services.create_account(current_user, **form.values())
        flash("Account created.")
    except AccountError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:acct_id>/edit", methods=["POST"])
@personal_login_required
def edit(acct_id):
    acct = _own_account_or_404(acct_id)
    form = AccountForm()
    linked = _stake_of(acct)
    if linked and (request.form.get("currency") or acct.currency) != acct.currency:
        flash(f"This account is your stake in {linked}: it stays in {acct.currency}, the business's currency.")
        return _back()
    try:
        if not form.validate_on_submit():
            raise AccountError(first_error(form))
        services.update_account(current_user, acct, **form.values())
        flash("Account updated.")
    except AccountError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:acct_id>/delete", methods=["POST"])
@personal_login_required
def delete(acct_id):
    acct = _own_account_or_404(acct_id)
    linked = _stake_of(acct)
    if linked:
        flash(f"This account is your stake in {linked}. Remove the link first (Accounts → your businesses).")
        return _back()
    name = acct.name
    services.delete_account(current_user, acct)
    flash(f"Account “{name}” deleted.")
    return _back()
