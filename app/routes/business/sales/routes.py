"""Sales: list of sales, the Record sale pop-up, and (administrators) Edit / Delete and the "seen" eye."""
from datetime import date

from flask import abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Location, Product, Role, StockMovement, Transaction
from app.routes.business.sales import bp
from app.routes.business.sales.forms import PaymentForm, SaleForm
from app.utils.periods import DAY_PERIODS
from app.routes.business.sales.page import SalesPage
from app.routes.business.sales.orders import check_credit, check_pay, set_customer, set_status, start
from app.routes.business.sales.services import (SaleError, delete_payment, delete_sale, lock_sale, parse_lines, record_payment, record_sale, sale_payments, update_sale)
from app.routes.business.seen.services import marks
from app.routes.business.stock.locations import describe
from app.routes.business.notifications.services import sync_alerts
from app.utils import history
from app.utils import taxes
from app.utils.audit import audit
from app.utils.refs import sale_or_404
from app.utils.permissions import require_role
from app.utils.tenant import scoped
from app.utils.money import fmt
from app.utils.money import major_number


def _place_error(form, exc):
    """A payment problem belongs under its box (Received now / Customer); anything else under the items."""
    target = getattr(form, exc.field, None) if getattr(exc, "field", None) else None
    if target is None:
        return str(exc)
    target.errors = list(target.errors) + [str(exc)]
    return None


def _tell_admins_about_price(sale):
    """A sale below or above the selling prices: the administrators (only them) get a notification."""
    from app.routes.business.notifications.services import notify, people_with_role

    how, diff = sale.price_check
    if how is None:
        return
    admins = [u for u in people_with_role(sale.business_id, Role.ADMIN) if u.id != current_user.id]
    if not admins:
        return
    cur = current_user.business.currency
    lines = ", ".join(f"{i.product_name} at {fmt(i.unit_price, cur, True)} instead of {fmt(i.system_price, cur, True)}"
                      for i in sale.items if i.system_price is not None and i.unit_price != i.system_price)
    if how == "under":
        title = f"Sold below the price: {sale.invoice_no}"
        body = f"{current_user.full_name} sold {lines}: {fmt(-diff, cur, True)} less than the selling prices."
    else:
        title = f"Sold above the price: {sale.invoice_no}"
        body = f"{current_user.full_name} sold {lines}: {fmt(diff, cur, True)} more than the selling prices."
    notify(sale.business_id, admins, kind="price", key=f"price:{sale.id}", title=title, body=body,
           link=url_for("sales.index", price=how))


def _render(form=None, open_modal=None, lines=None, line_error=None, status=200, edit_sale=None, payment_form=None,
            pay_sale=None, return_error=None, return_sale=None):
    page = SalesPage(current_user, search_text=request.args.get("q"), price_filter=request.args.get("price"),
                     step_filter=request.args.get("step"), period=request.args.get("period"),
                     unseen=request.args.get("seen") == "no")
    sales = page.listed_sales
    products = page.products_for_sale
    from app.models import Partner
    from app.models.business.sales import STATUSES
    from app.routes.business.sales.orders import credit_terms, owed_by_all

    partners = scoped(Partner).order_by(func.lower(Partner.name)).all()
    owes, (share, most), cur = owed_by_all(current_user.business_id), credit_terms(current_user.business), \
        current_user.business.currency
    added = taxes.added_bps(current_user.business, products)
    return render_template(
        "business/sales/index.html",
        page_title="Orders",
        page_detail=f"{page.month_orders} order{'' if page.month_orders == 1 else 's'} this month",
        step_filter=page.step_filter, step_counts=page.step_counts, statuses=STATUSES,
        period=page.period, period_text=page.period_text, periods=DAY_PERIODS, unseen=page.unseen,
        partners_json=[{"id": p.id, "name": p.name, "address": p.address or "", "email": p.email or "",
                        "phone": p.phone or "", "owes": major_number(owes.get(p.id, 0), cur)} for p in partners],
        credit={"share": share, "most": major_number(most, cur)},       # Settings → Known customers
        sales=sales,
        picked=_picked_from(sales),
        price_filter=page.price_filter,
        query_text=page.search_text, close_match=page.close_match,
        month_total=page.month_total,
        month_orders=page.month_orders,
        month_average=page.average_sale,
        last_total=page.last_month_same_days_total,
        same_label=page.compared_days_label,
        change=page.change_percent,
        today_total=page.today_total,
        today_orders=page.today_orders,
        top_customers=page.top_customers,
        top_products=page.top_products,
        products=products,
        products_json=[{"id": p.id, "sku": p.sku, "name": p.name, "qty": p.quantity, "tax_bp": added.get(p.id, 0),
                        "price": major_number(p.selling_price, current_user.business.currency)} for p in products],
        customers=page.customer_names,
        form=form or SaleForm(formdata=None),
        open_modal=open_modal,
        lines=lines or [],
        line_error=line_error,
        month_label=page.month_label,
        is_admin=page.is_admin,
        seen=marks(current_user.business_id, [("sale", s.id) for s in sales]),
        sale_data=sale_data,
        later=later_paid(sales) if page.is_admin else {},
        edit_sale=edit_sale,
        pending=page.sales_waiting_for_payment,
        payment_form=payment_form or PaymentForm(formdata=None),
        pay_sale=pay_sale,
        receipt_ref=session.pop("receipt", None) if status == 200 else None,
        can_print=can_print_receipt,
        paper=paper_of(request.cookies.get("cw_paper")),
        **_returns_context(sales, return_error, return_sale),
    ), status


def _returns_context(sales, error=None, sale=None):
    """Returns on the Sales list: what came back of each sale, who may return it, the Return pop-up's data."""
    from app.routes.business.stock.returns import may_return, sale_returned, sale_returns

    ids = [s.id for s in sales]
    returned = sale_returned(ids)
    return {"returns": sale_returns(ids),
            "return_data": lambda s: return_data(s, returned),
            "can_return": lambda s: may_return(current_user, s.created_by_id),
            "return_error": error, "return_open": return_data(sale) if sale is not None else None}


def later_paid(sales):
    """{sale id: received after the sale (Receive payment)} for a list of sales, in one database question."""
    ids = [s.id for s in sales]
    if not ids:
        return {}
    return dict(scoped(Transaction).filter(Transaction.source == "sale_payment", Transaction.source_id.in_(ids))
                .with_entities(Transaction.source_id, func.sum(Transaction.amount))
                .group_by(Transaction.source_id).all())


def sale_data(sale, later=None):
    """What the Edit pop-up needs for one sale (the items it holds are added back to what's available).
    `later`: what was received after the sale, when already known (the Sales list counts it for all at once)."""
    if later is None:
        later = sum(p.amount for p in sale_payments(sale))
    return {
        "id": sale.id, "no": sale.invoice_no, "customer": sale.customer_name, "date": sale.sold_on.isoformat(),
        "notes": sale.notes, "action": url_for("sales.edit", ref=sale.ref),
        "partner_id": sale.partner_id or "", "deliver": sale.status is not None, "deliver_to": sale.deliver_to or "",
        # paid at the sale (its own income entry) and paid later (Receive payment)
        "pending": sale.pending > 0,
        "paid_now": major_number(sale.paid - later, current_user.business.currency),
        "later": major_number(later, current_user.business.currency),
        "delete": url_for("sales.delete", ref=sale.ref),
        "lines": [{"product_id": i.product_id, "quantity": i.quantity,
                   "unit_price": major_number(i.unit_price, current_user.business.currency)} for i in sale.items if i.product_id],
        "held": {str(i.product_id): i.quantity for i in sale.items if i.product_id},
    }


@bp.route("/")
@require_role(Role.STAFF)
def index():
    return _render()


def _picked_from(sales):
    """{invoice number: "Coconut oil: Shelf A 10, Back store 55 · …"} — where each sale's items were taken."""
    notes = [f"Sale {s.invoice_no}" for s in sales]
    out = {}
    if not notes:
        return out
    rows = (scoped(StockMovement).filter(StockMovement.kind == "sale", StockMovement.note.in_(notes))
            .outerjoin(Location, StockMovement.location_id == Location.id).join(Product, StockMovement.product_id == Product.id)
            .with_entities(StockMovement.note, Product.name, Location.name, StockMovement.quantity)
            .order_by(StockMovement.id).all())
    grouped = {}
    for note, product, place, qty in rows:
        grouped.setdefault(note[5:], {}).setdefault(product, []).append(f"{place or 'no location'} {-qty:,}")
    for invoice, items in grouped.items():
        out[invoice] = " · ".join(f"{name}: {', '.join(parts)}" for name, parts in items.items())
    return out


def _flash_picks(picks):
    """Where to take the items from: the locations with the fewest first."""
    for name, taken in picks.items():
        flash(f"Take {name} from: {describe(taken)}.", "info")


@bp.route("/new", methods=["POST"])
@require_role(Role.STAFF)
def create():
    form = SaleForm()
    lines, raw, line_error = parse_lines(request.form, current_user.business.currency)
    valid = form.validate_on_submit()
    if valid and not line_error:
        try:
            partner, customer, paid_now, deliver = order_terms(form)
            sale, now_low, picks = record_sale(current_user, customer=customer, sold_on=form.sold_on.data,
                                               notes=form.notes.data or "", lines=lines, paid_now=paid_now)
            set_customer(sale, sale.customer_name, partner.id if partner else None)
            check_credit(sale, current_user.business, now=sale.paid)
            start(current_user, sale, deliver=deliver, deliver_to=form.deliver_to.data)
        except SaleError as exc:
            db.session.rollback()
            line_error = _place_error(form, exc)
        except IntegrityError:  # two sales got the same number at the same moment
            db.session.rollback()
            line_error = "Another order was saved at the same moment. Please press Save again."
        else:
            audit("sale_recorded", f"{sale.invoice_no} {sale.total}")
            _tell_admins_about_price(sale)           # below / above the selling price: only administrators know
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            cur = current_user.business.currency
            flash(f"Order {sale.invoice_no} saved — {fmt(sale.total, cur, True)}"
                  + (f", {fmt(sale.pending, cur, True)} still to be paid by {sale.customer_name}." if sale.pending else "."),
                  "success")
            if sale.status and sale.email:
                flash(f"{sale.customer_name} was emailed: order received.", "info")
            _flash_picks(picks)
            for product in now_low:
                flash(f"{product.name} is now below its minimum ({product.quantity:,} left).", "info")
            session["receipt"] = sale.ref           # the next Sales page opens "Print receipt" for it
            return redirect(url_for("sales.index"))
    return _render(form, open_modal="saleModal", lines=raw, line_error=line_error, status=422)


@bp.route("/<ref>/edit", methods=["POST"])
@require_role(Role.ADMIN)
def edit(ref):
    sale = sale_or_404(ref)
    form = SaleForm()
    lines, raw, line_error = parse_lines(request.form, current_user.business.currency)
    if form.validate_on_submit() and not line_error:
        was = history.order_snapshot(sale)
        try:
            partner, customer, paid_now, deliver = order_terms(form, sale)
            _, now_low, picks = update_sale(current_user, sale, customer=customer, sold_on=form.sold_on.data,
                                            notes=form.notes.data or "", lines=lines, paid_now=paid_now)
            set_customer(sale, sale.customer_name, partner.id if partner else None)
            check_credit(sale, current_user.business, now=sale.paid)
            if deliver and sale.status is None:                       # walk-in → now a known customer's order: steps
                start(current_user, sale, deliver=True)
            elif not deliver and sale.status is not None:
                sale.status, sale.deliver_to = None, None             # a walk-in: handed over at the counter
        except SaleError as exc:
            db.session.rollback()
            line_error = _place_error(form, exc)
        else:
            db.session.flush()
            history.log_changes("order", sale.id, was, history.order_snapshot(sale))
            audit("sale_edited", f"{sale.invoice_no} {sale.total}")
            sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
            db.session.commit()
            flash(f"Order {sale.invoice_no} updated — {fmt(sale.total, current_user.business.currency, True)}.", "success")
            _flash_picks(picks)
            for product in now_low:
                flash(f"{product.name} is now below its minimum ({product.quantity:,} left).", "info")
            return redirect(url_for("sales.index"))
    sale = sale_or_404(ref)
    data = dict(sale_data(sale), lines=raw)
    return _render(form, open_modal="saleModal", lines=raw, line_error=line_error, status=422, edit_sale=data)


@bp.route("/<ref>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete(ref):
    sale = sale_or_404(ref)
    number, sale_id = sale.invoice_no, sale.id
    from app.routes.business.stock.returns import has_returns
    from app.utils import confirm_code

    returned = has_returns(sale=sale) is not None
    if returned:
        # items came back: its returns and refunds go too, so the administrator's password first
        try:
            confirm_code.check_password(current_user, request.form.get("password"), "delete_order")
        except confirm_code.ConfirmError as exc:
            flash(str(exc), "error")
            return redirect(url_for("sales.index"))
    try:
        delete_sale(current_user, sale)
        history.forget("order", sale_id)
    except SaleError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("sales.index"))
    audit("sale_deleted", number + (" (with its returns)" if returned else ""))
    sync_alerts(current_user.business_id)   # low stock / return on investment: alert (and email) now
    db.session.commit()
    flash(f"Order {number} deleted, with its returns." if returned else f"Order {number} deleted — its items are back in stock.",
          "success")
    return redirect(url_for("sales.index"))


def order_terms(form, sale=None):
    """(customer, customer name, paid now, has steps): a walk-in pays in full and is handed over; a known customer
    may leave part to pay later (check_credit) and gets steps."""
    from app.models import Partner

    pid = (form.partner_id.data or "").strip()
    partner = scoped(Partner).filter(Partner.id == int(pid)).first() if pid.isdigit() else None
    if partner is None:
        return None, "Walk-in customer", None, False
    return partner, partner.name, form.paid_now.data, True


# ---------------------------------------------------------------- an order's steps, payment and customer
@bp.route("/<ref>/status", methods=["POST"])
@require_role(Role.STAFF)
def status(ref):
    """Change status: Received → Picked → On the way → Delivered (anyone who records orders). The partner is
    emailed when they have an email."""
    sale = sale_or_404(ref)
    try:
        step = set_status(current_user, sale, request.form.get("status") or "")
    except SaleError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return redirect(url_for("sales.index", **_kept_filters()))
    audit("order_status", f"{sale.invoice_no} {sale.status}")
    db.session.commit()
    flash(f"{sale.invoice_no}: {step.label.lower()}." + (f" {sale.customer_name} was emailed." if step.emailed_to else
          (" No email for this customer: call them if they need to know." if sale.partner_id or sale.status else "")),
          "success")
    return redirect(url_for("sales.index", **_kept_filters()))


@bp.route("/<ref>/customer", methods=["POST"])
@require_role(Role.STAFF)
def customer(ref):
    """Change customer: Walk-in customer or a known customer (someone new is added on the Customers page first)."""

    sale = sale_or_404(ref)
    from app.models import Partner
    pid = request.form.get("partner_id") or ""
    partner = scoped(Partner).filter(Partner.id == int(pid)).first() if pid.isdigit() else None
    if partner is None and pid:
        abort(404)
    name = partner.name if partner else "Walk-in customer"
    if sale.pending and partner is None:
        flash(f"{sale.invoice_no} still has money to come, so it needs a known customer, not a walk-in customer.", "error")
        return redirect(url_for("sales.index", **_kept_filters()))
    before = sale.customer_name
    set_customer(sale, name, partner.id if partner else None)
    from app.routes.business.sales.services import sale_payments as _payments, sale_transaction
    for tx in [sale_transaction(sale), *_payments(sale)]:          # Finance shows who paid
        if tx is not None:
            tx.party = sale.customer_name
    if before != sale.customer_name:
        history.log("order", sale.id, "customer", before=before, after=sale.customer_name)
    audit("order_customer", f"{sale.invoice_no}: {before} -> {sale.customer_name}")
    db.session.commit()
    flash(f"{sale.invoice_no}: the customer is now {sale.customer_name}.", "success")
    return redirect(url_for("sales.index", **_kept_filters()))


def _kept_filters():
    """Back to the list as it was (search and filters)."""
    return {k: v for k, v in (("q", request.form.get("q")), ("step", request.form.get("step")),
                              ("price", request.form.get("price")), ("period", request.form.get("period")),
                              ("seen", request.form.get("seen"))) if v}


# ---------------------------------------------------------------- payments for pending sales
@bp.route("/<ref>/history")
@require_role(Role.STAFF)
def order_history(ref):
    """⋮ › History: the list shown in the History pop-up (when, who, what changed)."""
    sale = sale_or_404(ref)
    return render_template("business/_history.html", entries=history.order_history(sale))


@bp.route("/<ref>/payment", methods=["POST"])
@require_role(Role.STAFF)
def payment(ref):
    """The customer pays what was pending (all of it or part)."""
    sale = sale_or_404(ref)
    form = PaymentForm()
    if form.validate_on_submit() and not (form.note.data or "").strip():          # a note, e.g. how it was paid
        form.note.errors = list(form.note.errors) + ["Add a note, e.g. MoMo or cash"]
    elif form.validate_on_submit():
        try:
            lock_sale(sale)                                                  # (another payment at the same moment)
            check_pay(sale, form.amount.data, current_user.business)       # known-customer limits
            tx = record_payment(current_user, sale, amount=form.amount.data, paid_on=form.paid_on.data, note=form.note.data)
        except SaleError as exc:
            db.session.rollback()
            target = getattr(form, exc.field or "amount")
            target.errors = list(target.errors) + [str(exc)]
        else:
            audit("sale_payment", f"{sale.invoice_no} {tx.amount}")
            db.session.commit()
            cur = current_user.business.currency
            flash(f"{fmt(tx.amount, cur, True)} received from {sale.customer_name} for {sale.invoice_no}. "
                  + (f"{fmt(sale.pending, cur, True)} still to be paid." if sale.pending else "It is now paid in full."),
                  "success")
            return redirect(url_for("sales.index"))
    return _render(open_modal="payModal", payment_form=form, pay_sale=sale, status=422)


@bp.route("/<ref>/payments/<int:tx_id>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def delete_payment_route(ref, tx_id):
    sale = sale_or_404(ref)
    tx = next((p for p in sale_payments(sale) if p.id == tx_id), None)
    if tx is None:
        abort(404)
    amount = tx.amount
    note = tx.description.split(" — ", 1)[1] if " — " in (tx.description or "") else None
    delete_payment(sale, tx)
    history.log("order", sale.id, "payment_removed", after=fmt(amount, current_user.business.currency, True), note=note)
    audit("sale_payment_deleted", f"{sale.invoice_no} {amount}")
    db.session.commit()
    flash(f"Payment removed: {fmt(sale.pending, current_user.business.currency, True)} is pending again on {sale.invoice_no}.", "success")
    return redirect(url_for("sales.index"))


# ---------------------------------------------------------------- returns: a customer brings items back
def return_data(sale, returned=None):
    """What the Return pop-up needs for one sale (stock/returns.py)."""
    from app.routes.business.stock.returns import sale_lines_for_return

    cur = current_user.business.currency
    return {"action": url_for("sales.return_items", ref=sale.ref), "no": sale.invoice_no, "customer": sale.customer_name,
            "date": sale.sold_on.isoformat(),
            "lines": [dict(line, price=major_number(line["price"], cur)) for line in sale_lines_for_return(sale, returned)]}


@bp.route("/<ref>/return", methods=["POST"])
@require_role(Role.STAFF)
def return_items(ref):
    """Items of a sale come back: into stock, and the money goes back to the customer. Only the person who recorded
    the sale, or an administrator."""
    from app.routes.business.stock.returns import ReturnError, may_return, return_sale

    sale = sale_or_404(ref)
    if not may_return(current_user, sale.created_by_id):
        abort(403)
    if not (request.form.get("reason") or "").strip() and not request.environ.get("cw.bridged"):
        return _render(open_modal="returnModal", return_error="Pick a reason.", return_sale=sale, status=422)
    wanted = {}
    for item_id, qty in zip(request.form.getlist("item_id"), request.form.getlist("item_qty")):
        if (item_id or "").isdigit() and (qty or "").strip():
            try:
                wanted[int(item_id)] = int(qty)
            except ValueError:
                return _render(open_modal="returnModal", return_error="Enter whole numbers.", return_sale=sale, status=422)
    try:
        occurred_on = date.fromisoformat(request.form.get("occurred_on") or "")
    except ValueError:
        occurred_on = None
    try:
        ret = return_sale(current_user, sale, wanted, occurred_on=occurred_on, reason=request.form.get("reason") or "")
    except ReturnError as exc:
        db.session.rollback()
        return _render(open_modal="returnModal", return_error=str(exc), return_sale=sale, status=422)
    audit("sale_return", f"{ret.txn_no} of {sale.invoice_no}: {ret.quantity} items, {ret.refund}")
    sync_alerts(current_user.business_id)
    db.session.commit()
    cur = current_user.business.currency
    credited, cash = ret.credited or 0, ret.refund - (ret.credited or 0)
    money = " and ".join(part for part in (
        f"{fmt(credited, cur, True)} taken off what {sale.customer_name} still owed" if credited else "",
        f"{fmt(cash, cur, True)} paid back to {sale.customer_name}" if cash else "") if part)
    flash(f"{ret.txn_no}: {ret.quantity:,} item{'' if ret.quantity == 1 else 's'} of {sale.invoice_no} back in stock "
          f"(in Bulk H/W), {money}.", "success")
    return redirect(url_for("sales.index"))


# ---------------------------------------------------------------- receipts
PAPERS = {"58": "58 mm roll", "80": "80 mm roll", "a4": "A4 page"}


def paper_of(value):
    return value if value in PAPERS else "80"


PRINT_HOURS = 24        # a receipt prints during the first day; after that it is only a copy to look at (⋮ › Proof)


def can_print_receipt(sale):
    from datetime import timedelta

    from app.models.mixins import as_utc, utcnow

    return utcnow() - as_utc(sale.created_at) < timedelta(hours=PRINT_HOURS)


def render_receipt(sale, paper, logo_src=None, copy_only=False):
    """The receipt page for a sale (website and desktop app). logo_src: an absolute address for the logo when the
    page is shown away from the website (the desktop app shows it from memory, where /… addresses don't work)."""
    from app.models.mixins import as_utc
    from app.utils.taxes import rate_text
    from app.utils.timezones import local_now, name_for, zone

    from app.models import StockReturn

    business = current_user.business
    made = as_utc(sale.created_at).astimezone(zone(name_for(current_user)))
    # returns of this sale: what came back counts off the total; on a sale not fully paid it first came off the debt
    back = StockReturn.query.filter(StockReturn.kind == "sale", StockReturn.sale_id == sale.id).order_by(StockReturn.id).all()
    return render_template("business/sales/receipt.html", sale=sale, business=business, paper=paper_of(paper),
                           made=made, payments=sale_payments(sale), returns=back,
                           credited=sum(r.credited or 0 for r in back), country=business.company.country_info, rate_text=rate_text,
                           company=business.company,
                           printed=local_now(current_user), logo_src=logo_src, copy_only=copy_only)


@bp.route("/<ref>/receipt")
@require_role(Role.STAFF)
def receipt(ref):
    """The sale's receipt, ready to print: on a receipt printer's roll (58 or 80 mm) or an A4 page.
    Opened in the "Print receipt" pop-up after a sale, and from the printer button on each sale."""
    from flask import make_response

    sale = sale_or_404(ref)
    response = make_response(render_receipt(sale, request.args.get("paper") or request.cookies.get("cw_paper"),
                                            copy_only=not can_print_receipt(sale)))
    # framed only by our own Sales page (every other page denies framing)
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Content-Security-Policy"] = "frame-ancestors 'self'; base-uri 'self'; object-src 'none'; form-action 'self'"
    response.headers["Content-Security-Policy-Report-Only"] = "frame-ancestors 'self'"
    return response
