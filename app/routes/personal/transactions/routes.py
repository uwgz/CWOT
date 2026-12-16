"""Transactions page: the ledger, Add / Edit transaction pop-ups, repeat (weekly, monthly …) and Download
(PDF or Excel, see export.py)."""
from flask import Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.routes.personal.accounts import services as accounts
from app.routes.personal.dashboard import services as dashboard
from app.routes.personal.transactions import bp
from app.routes.personal.transactions import export as tx_export
from app.routes.personal.transactions import services
from app.routes.personal.transactions.forms import RepeatForm, TransactionForm
from app.routes.personal.transactions.services import TransactionError
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required

PAGE_LIMIT = 500


def _back():
    return redirect(url_for("personal.transactions.index"))


@bp.route("")
@personal_login_required
def index():
    services.run_due_recurring(current_user)
    s = dashboard.summary(current_user)
    rows = services.flag_transactions(current_user, services.all_tx(current_user, limit=PAGE_LIMIT), s)
    inc, exp, xfer = services.tx_totals(current_user)
    from app.models import OwnerTransfer

    waiting = (OwnerTransfer.query.filter(OwnerTransfer.person_id == current_user.id,
                                          OwnerTransfer.status.in_(("waiting_business", "waiting_person")))
               .order_by(OwnerTransfer.id).all())
    waiting += (OwnerTransfer.query.filter_by(person_id=current_user.id, status="done", undo_asked_by="business")
                .order_by(OwnerTransfer.id).all())
    return render_template("personal/transactions/index.html", rows=rows, inc=inc, exp=exp, xfer=xfer, s=s,
                           limit=PAGE_LIMIT, accts=accounts.get_accounts(current_user), edit_cutoff=services.edit_cutoff(),
                           stakes=set(services._stakes(current_user)), owner_waiting=waiting,
                           owner_tx=services.owner_rows(current_user, rows),
                           export_types=tx_export.TYPES, export_periods=tx_export.PERIODS)


@bp.route("/new", methods=["POST"])
@personal_login_required
def create():
    form = TransactionForm()
    if not form.validate_on_submit():
        flash(first_error(form))
        return _back()
    try:
        flash(services.add_transaction(current_user, kind=form.kind.data, **form.values()))
    except TransactionError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:tid>/edit", methods=["POST"])
@personal_login_required
def edit(tid):
    form = TransactionForm()
    if not form.validate_on_submit():
        flash(first_error(form))
        return _back()
    try:
        flash(services.edit_transaction(current_user, tid, **form.values()))
    except TransactionError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:tid>/delete", methods=["POST"])
@personal_login_required
def delete(tid):
    try:
        services.delete_transaction(current_user, tid)
        flash("Transaction deleted.")
    except TransactionError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:tid>/repeat", methods=["POST"])
@personal_login_required
def repeat(tid):
    form = RepeatForm()
    try:
        if not form.validate_on_submit():
            raise TransactionError(first_error(form))
        flash(services.make_recurring(current_user, tid, form.frequency.data))
    except TransactionError as e:
        flash(str(e))
    return _back()


@bp.route("/<int:tid>/repeat/stop", methods=["POST"])
@personal_login_required
def stop_repeat(tid):
    try:
        services.end_recurring(current_user, tid)
        flash("Recurring stopped.")
    except TransactionError as e:
        flash(str(e))
    return _back()


@bp.route("/export")
@personal_login_required
def export():
    """Download the transactions as a PDF or an Excel file, for a period and a type (the Download pop-up)."""
    from app.utils.timezones import local_now

    ex = tx_export
    fmt = request.args.get("format", "pdf")
    if fmt not in ("pdf", "xlsx"):
        abort(404)
    made = local_now(current_user).replace(tzinfo=None)
    try:
        rows, chosen = ex.collect(current_user, request.args.get("type", "all"), request.args.get("period", "all"),
                                  request.args.get("from"), request.args.get("to"))
    except ex.ExportError as e:
        flash(str(e))
        return _back()
    name = f"transactions-{made:%Y-%m-%d}.{fmt}"
    if fmt == "pdf":
        body, mime = ex.pdf(current_user, rows, chosen, made), "application/pdf"
    else:
        body, mime = ex.xlsx(current_user, rows, chosen, made), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(body, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                  "Cache-Control": "no-store"})
