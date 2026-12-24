"""The desktop app's Sales, Stock, Finance and Manufacture pages, from the same page classes as the website
(app/routes/business/<page>/page.py); actions go through the website's services. Amounts in normal units.

    GET  /api/v1/sales?q=&price=under|over        POST /api/v1/sales                 POST /api/v1/sales/<ref>/payment
    GET  /api/v1/stock?q=&where=                  POST /api/v1/stock/buy
    GET  /api/v1/stock/shelves                    (3D view: locations and what each holds)
    GET  /api/v1/finance?period=&kind=&q=         POST /api/v1/finance/income|expense
"""

from flask import request
from flask_login import current_user
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import Role
from app.routes.api import bp, error
from app.utils.audit import audit
from app.utils import taxes
from app.utils.money import fmt, major_number
from app.utils.tenant import scoped


def _cur():
    return current_user.business.currency


def _mj(v):
    return major_number(v or 0, _cur())


def _need(role, what):
    if not current_user.has_role(role):
        return error(403, "forbidden", f"{what} is not part of your role.")
    return None


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _form(cls, data, **kwargs):
    """One of the website's forms, filled from JSON (the token stands in for the form's CSRF token)."""
    return cls(formdata=MultiDict(data), meta={"csrf": False}, **kwargs)


def _errors(form):
    """{field: first message} of a form that didn't validate."""
    return {name: errs[0] for name, errs in form.errors.items() if errs}


def _seen(found, kind, rid):
    m = found.get((kind, rid))
    if not m:
        return {"on": False, "tip": "Not seen yet"}
    who = m.seen_by.first_name if m.seen_by else "an administrator"
    return {"on": True, "tip": f"Seen by {who} · {m.seen_at:%b} {m.seen_at.day}, {m.seen_at.year}"}


def _invalid(form, message="Some details need fixing."):
    return error(422, "invalid", next(iter(_errors(form).values()), message), fields=_errors(form))


# ================================================================ Sales

def _local(at):
    """A moment in the signed-in person's own time zone, as "2026-12-14T09:31" (what the website shows them)."""
    from app.utils.timezones import local_now

    return local_now(current_user, at).strftime("%Y-%m-%dT%H:%M") if at else None


def _sale_row(s, later, picked, admin, seen=None):
    """One order on the list, as the website's Orders page shows it: its step (Received → Picked → On the way →
    Delivered, or handed over at the counter), its partner, how much is paid, and whether its receipt still prints."""
    from app.routes.business.sales.routes import can_print_receipt

    how, diff = s.price_check if admin else (None, 0)
    partner = s.partner if s.partner_id else None
    return {"id": s.id, "ref": s.ref, "number": s.invoice_no, "seen": _seen(seen or {}, "sale", s.id), "date": s.sold_on.isoformat(), "customer": s.customer_name,
            "items": s.items_summary, "notes": s.notes or "", "total": _mj(s.total), "pending": _mj(s.pending),
            "paid": _mj(s.paid), "pay_state": s.pay_state,
            "paid_later": _mj(later.get(s.id, 0)), "price": how, "price_diff": _mj(diff),
            "by": s.created_by.full_name if getattr(s, "created_by", None) else "", "picked": picked.get(s.invoice_no, ""),
            # the steps: None = handed over at the counter (no steps)
            "status": s.status, "step": s.step, "step_label": s.step_label, "deliver_to": s.deliver_to or "",
            "steps": [{"status": st.status, "label": st.label, "at": _local(st.at),
                       "by": st.user.first_name if st.user else "", "emailed": bool(st.emailed_to)} for st in s.steps],
            "partner_id": s.partner_id,
            "partner": None if partner is None else {"phone": partner.phone or "", "email": partner.email or ""},
            "can_print": can_print_receipt(s)}


def _with_returns(sales, rows):
    """Returns on the Sales list (stock/returns.py): what came back of each sale, whether this person may return it
    (who recorded it, or an administrator), and the Return pop-up's rows."""
    from app.routes.business.stock.returns import may_return, sale_lines_for_return, sale_returned, sale_returns

    ids = [s.id for s in sales]
    back, done = sale_returned(ids), sale_returns(ids)
    for s, row in zip(sales, rows):
        r = done.get(s.id)
        row["returned"] = {"quantity": r["quantity"], "refund": _mj(r["refund"]), "numbers": r["numbers"]} if r else None
        row["can_return"] = may_return(current_user, s.created_by_id)
        row["return_lines"] = [dict(line, price=_mj(line["price"])) for line in sale_lines_for_return(s, back)]
    return rows


def _whole(value):
    """A percentage as the website shows it (Jinja's |round|int: halves away from zero), e.g. 18.9 → 19, −2.5 → −3."""
    if value is None:
        return None
    from decimal import ROUND_HALF_UP, Decimal
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@bp.route("/sales")
def sales():
    from sqlalchemy import func

    from app.models import Partner
    from app.models.business.sales import STATUSES
    from app.routes.business.sales.page import SalesPage
    from app.routes.business.sales.routes import _picked_from, later_paid
    from app.routes.business.seen.services import marks

    stop = _need(Role.STAFF, "Sales")
    if stop:
        return stop
    page = SalesPage(current_user, search_text=request.args.get("q"), price_filter=request.args.get("price"),
                     step_filter=request.args.get("step"))
    rows = page.listed_sales
    later = later_paid(rows) if page.is_admin else {}
    picked = _picked_from(rows)
    seen = marks(current_user.business_id, [("sale", x.id) for x in rows])
    from app.routes.business.sales.orders import credit_terms, owed_by_all

    owes, (share, most) = owed_by_all(current_user.business_id), credit_terms(current_user.business)
    added = taxes.added_bps(current_user.business, page.products_for_sale)
    return {
        "currency": _cur(), "admin": page.is_admin, "month_label": page.month_label,
        "q": page.search_text, "close_match": getattr(page, "close_match", False), "price": page.price_filter,
        "step": page.step_filter, "step_counts": page.step_counts,
        "statuses": [{"key": k, "label": label} for k, label in STATUSES],
        "partners": [{"id": pt.id, "name": pt.name, "phone": pt.phone or "", "email": pt.email or "",
                      "address": pt.address or "", "owes": _mj(owes.get(pt.id, 0))}
                     for pt in scoped(Partner).order_by(func.lower(Partner.name))],
        "credit": {"share": share, "most": _mj(most)},        # Settings → Known customers
        "kpis": {"month_total": _mj(page.month_total), "month_orders": page.month_orders,
                 "change": page.change_percent,
                 "compare_label": page.compared_days_label,
                 "last_total": _mj(page.last_month_same_days_total),
                 "average": _mj(page.average_sale),
                 "today_total": _mj(page.today_total), "today_orders": page.today_orders},
        "sales": _with_returns(rows, [_sale_row(s, later, picked, page.is_admin, seen) for s in rows]),
        "pending": [{"ref": s.ref, "number": s.invoice_no, "customer": s.customer_name, "date": s.sold_on.isoformat(),
                     "pending": _mj(s.pending), "total": _mj(s.total)} for s in page.sales_waiting_for_payment],
        "top_customers": [{"name": n, "amount": _mj(int(a or 0))} for n, a in page.top_customers],
        "top_products": [{"name": n, "amount": _mj(int(a or 0))} for n, a in page.top_products],
        "products": [{"id": p.id, "sku": p.sku, "name": p.name, "quantity": p.quantity, "unit": p.unit,
                      "price": _mj(p.selling_price), "tax_bp": added.get(p.id, 0)} for p in page.products_for_sale],
        "customers": page.customer_names,
    }


@bp.route("/sales/<ref>")
def sale_detail(ref):
    """One sale, for its pop-up and for Edit: the items as they can be changed, and the payments received later."""
    from app.routes.business.sales.services import sale_payments
    from app.utils.refs import sale_or_404

    stop = _need(Role.STAFF, "Sales")
    if stop:
        return stop
    sale = sale_or_404(ref)
    payments = sale_payments(sale)
    later = sum(p.amount for p in payments)
    return {
        "ref": sale.ref, "number": sale.invoice_no, "customer": sale.customer_name, "date": sale.sold_on.isoformat(),
        "notes": sale.notes or "", "total": _mj(sale.total), "pending": _mj(sale.pending),
        "paid_now": _mj(sale.paid - later), "later": _mj(later), "is_pending": sale.pending > 0,
        "lines": [{"product_id": i.product_id, "name": i.product_name, "quantity": i.quantity,
                   "unit_price": _mj(i.unit_price)} for i in sale.items if i.product_id],
        "held": {str(i.product_id): i.quantity for i in sale.items if i.product_id},
        "payments": [{"id": p.id, "amount": _mj(p.amount), "date": p.occurred_on.isoformat(),
                      "note": p.description or ""} for p in payments],
        "partner_id": sale.partner_id,
    }


@bp.route("/sales", methods=["POST"])
def record_sale():
    """Create an order with the website's rules: {"partner_id": "" (walk-in: paid in full) or a known customer's id
    (gets steps), "paid_now" (a known customer: empty = in full; the rest within Settings → Known customers), "date", "notes", "lines": [{"product_id", "quantity", "unit_price"}]}."""
    from sqlalchemy.exc import IntegrityError

    from app.models import Partner
    from app.routes.business.notifications.services import sync_alerts
    from app.routes.business.sales.forms import SaleForm
    from app.routes.business.sales.orders import check_credit, set_customer, start
    from app.routes.business.sales.routes import _tell_admins_about_price
    from app.routes.business.sales.services import SaleError, parse_lines
    from app.routes.business.sales.services import record_sale as save_sale
    from app.routes.business.stock.locations import describe

    stop = _need(Role.STAFF, "Creating orders")
    if stop:
        return stop
    data = _body()
    lines_in = data.get("lines") if isinstance(data.get("lines"), list) else []
    fields = MultiDict({"sold_on": str(data.get("date") or ""), "notes": str(data.get("notes") or ""),
                        "paid_now": "" if data.get("paid_now") is None else str(data.get("paid_now"))})
    partner = None
    pid = str(data.get("partner_id") or "").strip()
    if pid:
        partner = scoped(Partner).filter(Partner.id == int(pid)).first() if pid.isdigit() else None
        if partner is None:
            return error(422, "invalid", "That customer isn't there any more. Pick another one.",
                         fields={"partner_id": "That customer isn't there any more. Pick another one."})
    fields.add("partner_id", str(partner.id) if partner else "")
    for line in lines_in[:100]:
        if isinstance(line, dict):
            fields.add("item_product", str(line.get("product_id") or ""))
            fields.add("item_qty", str(line.get("quantity") or ""))
            fields.add("item_price", str(line.get("unit_price") if line.get("unit_price") is not None else ""))
    form = SaleForm(formdata=fields, meta={"csrf": False})
    lines, _, line_error = parse_lines(fields, _cur())
    if not form.validate():
        return _invalid(form)
    if line_error or not lines:
        return error(422, "invalid", line_error or "Add at least one item.", fields={"lines": line_error or "Add at least one item."})
    # a walk-in pays in full and is handed over; a known customer may leave part to pay later and gets steps
    customer, deliver = (partner.name, True) if partner else ("Walk-in customer", False)
    paid_now = form.paid_now.data if partner else None
    try:
        sale, now_low, picks = save_sale(current_user, customer=customer, sold_on=form.sold_on.data,
                                         notes=form.notes.data, lines=lines, paid_now=paid_now)
        set_customer(sale, sale.customer_name, partner.id if partner else None)
        check_credit(sale, current_user.business, now=sale.paid)
        start(current_user, sale, deliver=deliver)
    except SaleError as exc:
        db.session.rollback()
        field = exc.field or "lines"
        return error(422, "invalid", str(exc), fields={field: str(exc)})
    except IntegrityError:
        db.session.rollback()
        return error(409, "busy", "Another order was saved at the same moment. Please save again.")
    audit("sale_recorded", f"{sale.invoice_no} {sale.total} (desktop app)")
    _tell_admins_about_price(sale)
    sync_alerts(current_user.business_id)
    db.session.commit()
    cur = _cur()
    message = f"Order {sale.invoice_no} saved — {fmt(sale.total, cur, True)}" + (
        f", {fmt(sale.pending, cur, True)} still to be paid by {sale.customer_name}." if sale.pending else ".")
    return {"ok": True, "number": sale.invoice_no, "ref": sale.ref, "message": message,
            "emailed": bool(sale.status and sale.email),
            "take_from": [f"Take {name} from: {describe(taken)}." for name, taken in picks.items()],
            "now_low": [f"{p.name} is now below its minimum ({p.quantity:,} left)." for p in now_low]}


@bp.route("/sales/<ref>/receipt")
def sale_receipt(ref):
    """The sale's receipt as a page (HTML) to print: ?paper=58|80|a4 — the website's own receipt."""
    from app.routes.business.media import logo_url
    from app.routes.business.sales.routes import render_receipt
    from app.utils.refs import sale_or_404

    stop = _need(Role.STAFF, "Sales")
    if stop:
        return stop
    from app.routes.business.sales.routes import can_print_receipt

    sale = sale_or_404(ref)
    logo = request.host_url.rstrip("/") + logo_url(current_user.business) if current_user.business.company.logo_version else None
    # as on the website: a receipt prints during the first 24 hours; after that (or with ?view=1) it is a copy
    copy_only = bool(request.args.get("view")) or not can_print_receipt(sale)
    return (render_receipt(sale, request.args.get("paper"), logo_src=logo, copy_only=copy_only), 200,
            {"Content-Type": "text/html; charset=utf-8"})


@bp.route("/sales/<ref>/payment", methods=["POST"])
def sale_payment(ref):
    """The customer pays what was pending: {"amount", "date", "note"}."""
    from app.routes.business.sales.forms import PaymentForm
    from app.routes.business.sales.services import SaleError, lock_sale, record_payment
    from app.utils.refs import sale_or_404

    stop = _need(Role.STAFF, "Receiving payments")
    if stop:
        return stop
    sale = sale_or_404(ref)
    data = _body()
    form = _form(PaymentForm, {"amount": str(data.get("amount") or ""), "paid_on": str(data.get("date") or ""),
                               "note": str(data.get("note") or "")})
    if not form.validate():
        return _invalid(form)
    from app.routes.business.sales.orders import check_pay

    try:
        lock_sale(sale)                                                # (another payment at the same moment)
        check_pay(sale, form.amount.data, current_user.business)       # known-customer limits
        tx = record_payment(current_user, sale, amount=form.amount.data, paid_on=form.paid_on.data, note=form.note.data)
    except SaleError as exc:
        db.session.rollback()
        return error(422, "invalid", str(exc), fields={exc.field or "amount": str(exc)})
    audit("sale_payment", f"{sale.invoice_no} {tx.amount} (desktop app)")
    db.session.commit()
    cur = _cur()
    return {"ok": True, "message": f"{fmt(tx.amount, cur, True)} received from {sale.customer_name} for {sale.invoice_no}. "
            + (f"{fmt(sale.pending, cur, True)} still to be paid." if sale.pending else "It is now paid in full.")}


def _capacity_details(cap):
    """The numbers behind "How much loss can we afford?" (the website's Notes → Your numbers today)."""
    out = {"months_measured": cap.get("months_measured") or 0, "avg_cash_in": _mj(cap.get("avg_cash_in") or 0),
           "avg_cash_out": _mj(cap.get("avg_cash_out") or 0), "avg_running": _mj(cap.get("avg_running") or 0),
           "avg_salaries": _mj(cap.get("avg_salaries") or 0), "avg_operating": _mj(cap.get("avg_operating") or 0),
           "stock_value": _mj(cap.get("stock_value") or 0),
           "window_start": cap["window_start"].isoformat() if cap.get("window_start") else None,
           "window_end": cap["window_end"].isoformat() if cap.get("window_end") else None}
    if cap.get("configured"):
        s = cap["settings"]
        out.update({"cash_counted": _mj(cap["cash_counted"]), "in_since": _mj(cap["in_since"]), "out_since": _mj(cap["out_since"]),
                    "debts": _mj(cap["debts"]), "debts_counted": _mj(cap.get("debts_counted") or 0), "net_cash": _mj(cap["net_cash"]), "reserve": _mj(cap["reserve"]),
                    "capacity": _mj(cap["capacity"]), "headroom": _mj(cap["headroom"]),
                    "reserve_in_months": cap.get("reserve_in_months"),
                    "runway_until": cap["runway_until"].isoformat() if cap.get("runway_until") else None,
                    "reserve_months": s.reserve_months, "target_months": s.target_months,
                    "cash_set_at": str(s.cash_set_at)[:10] if s.cash_set_at else None})
    return out


# ================================================================ Stock

def _types_json():
    from app.routes.business.stock.types import json_list

    return json_list(current_user.business.company.id)


def _tax_rates_json():
    from app.routes.business.stock.routes import _tax_rates

    return [{"id": r.id, "label": r.label, "default": bool(r.is_default), "bp": r.rate_bp or 0} for r in _tax_rates()]


@bp.route("/stock/shelves")
def stock_shelves():
    """Stock → ≡ → 3D view (the website's /stock/shelves)."""
    from app.routes.business.stock.locations import shelf_map

    return _need(Role.STAFF, "Stock") or shelf_map(current_user.business_id)


@bp.route("/stock")
def stock():
    from app.routes.business.rentals.services import overview
    from app.routes.business.stock.page import LOCATIONS_SHOWN, StockPage
    from app.routes.business.stock.routes import MANAGE_ROLE

    stop = _need(Role.STAFF, "Stock")
    if stop:
        return stop
    page = StockPage(current_user, search_text=request.args.get("q"), type_id=request.args.get("type") or "")
    bid, products, places, purchases = current_user.business_id, page.products, page.locations, page.listed_purchases
    where, found = page.locations_matching(request.args.get("where"))
    last_buy = page.last_purchase_date
    rentals, stats = overview(bid)
    from app.routes.business.rentals.services import equipment_overview

    gear, gear_stats = equipment_overview(bid)
    from app.routes.business.seen.services import marks
    from app.routes.business.stock.pricing import settings as pricing_settings
    from app.routes.business.stock.routes import _photos_of
    from app.utils.money import decimals

    admin = current_user.has_role(Role.ADMIN)
    seen = marks(bid, [("purchase", m.id) for m in purchases])
    from app.routes.business.stock.returns import may_return, purchase_returned

    sent_back = purchase_returned([m.id for m in purchases])
    photos = _photos_of({m.product_id for m in purchases} | {p.id for p in products})   # (Stock › ⋮ › Photos)
    deletable = page.deletable_product_ids
    return {
        "currency": _cur(), "decimals": decimals(_cur()), "can_buy": current_user.has_role(MANAGE_ROLE), "admin": admin,
        "close_match": getattr(page, "close_match", False),
        "can_move": current_user.has_role(Role.STAFF), "can_place": current_user.has_role(Role.MANAGER),
        "can_photo": current_user.has_role(Role.MANAGER),           # product photos: managers and administrators
        "pricing": pricing_settings(current_user.business) if admin else None,
        # Settings → Receipts and tax: each product's tax type (when registered for VAT): set when it is first bought,
        # changed with its price (administrators); its VAT goes inside the price
        "tax_rates": (_tax_rates_json() if current_user.has_role(MANAGE_ROLE) and current_user.business.company.vat_registered
                      else []),
        # every product has a type (Settings → Receipts and tax): exempt ones sell without VAT
        "product_types": _types_json(), "vat_registered": bool(current_user.business.company.vat_registered),
        "tax_added": taxes.adds_tax(current_user.business),
        "all_locations": [{"id": loc.id, "name": loc.name, "bulk": loc.is_bulk, "items": int(qty)} for loc, _, qty in places],
        "q": page.search_text, "where": where,
        "kpis": {"items": len(products), "low": len(page.low_products),
                 "value": _mj(page.stock_value),
                 "last_purchase": last_buy.isoformat() if last_buy else None},
        "waiting": [{"id": p.id, "name": p.name, "sku": p.sku, "quantity": n, "unit": p.unit, "place": loc.name,
                     "place_id": loc.id}
                    for p, loc, n in page.waiting_in_bulk],
        "products": [{"id": p.id, "ref": p.ref, "sku": p.sku, "name": p.name, "base_name": p.base_name, "variant": p.variant or "", "quantity": p.quantity, "unit": p.unit,
                      "min_level": p.min_level, "cost": _mj(p.average_cost), "latest_cost": _mj(p.unit_cost), "made": bool(p.made), "price": _mj(p.selling_price), "low": p.is_low,
                      "tax": p.tax_rate_id, "type": p.type_id, "description": p.description or "",
                      "photos": [ph["code"] for ph in photos.get(p.id, [])],
                      "deletable": p.id in deletable,
                      "where": [{"id": loc.id, "name": loc.name, "quantity": n, "bulk": loc.is_bulk} for loc, n in p.where]}
                     for p in products],
        "movements": [{"kind": m.kind, "name": m.product.name, "quantity": m.quantity, "date": m.occurred_on.isoformat(),
                       "total": _mj(m.total_cost) if m.kind in ("purchase", "opening") else None}
                      for m in page.recent_movements[:8]],
        "locations": [{"id": loc.id, "name": loc.name, "products": n, "items": int(qty), "bulk": loc.is_bulk}
                      for loc, n, qty in found[:LOCATIONS_SHOWN]],
        "locations_found": len(found), "locations_total": len(places), "locations_empty": page.empty_locations,
        "moves": [{"name": t.product.name if t.product else "", "quantity": t.quantity, "from": t.from_name, "to": t.to_name}
                  for t in page.recent_transfers],
        "purchases": [{"id": m.id, "product_id": m.product_id, "seen": _seen(seen, "purchase", m.id),
                       "photos": [ph["code"] for ph in photos.get(m.product_id, [])],
                       "date": m.occurred_on.isoformat(), "number": m.txn_no or "", "name": m.product.name,
                       "base_name": m.product.base_name, "variant": m.product.variant or "",
                       "product_ref": m.product.ref, "description": m.product.description or "",
                       "sku": m.product.sku, "quantity": m.quantity, "cost": _mj(m.unit_cost), "total": _mj(m.total_cost),
                       "notes": m.note or "", "by": m.user.full_name if m.user else "",
                       # returns (stock/returns.py): sent back so far, and whether this person may send it back
                       "returned": sent_back.get(m.id, {}).get("quantity", 0), "in_stock": m.product.quantity,
                       "can_return": may_return(current_user, m.user_id)} for m in purchases],
        "can_rent": current_user.has_role(Role.MANAGER),
        "rentals": [{"id": i.id, "name": i.name, "quantity": i.quantity, "active": i.is_active,
                     "rate": f"{fmt(i.rate, _cur())} {i.rate_label}", "paid_pct": stats[i.id].get("paid_pct"),
                     "rate_value": _mj(i.rate), "rate_unit": i.rate_unit, "rate_label": i.rate_label,
                     "cost": _mj(i.cost), "acquired_on": i.acquired_on.isoformat() if i.acquired_on else None,
                     "note": i.note or "", "breakeven_on": i.breakeven_on.isoformat() if i.breakeven_on else None,
                     "income": _mj(stats[i.id]["income"]), "expenses": _mj(stats[i.id]["expenses"]),
                     "net": _mj(stats[i.id]["net"]), "paid_back": bool(stats[i.id]["paid_back"]),
                     "missing": _mj(stats[i.id]["missing"]), "estimate_label": stats[i.id]["estimate_label"],
                     "count": stats[i.id]["count"], "years": round((i.useful_months or 36) / 12, 1)}
                    for i in rentals],
        # Property › Business equipment: what it cost, how much is used up so far (depreciation) and its value now
        "equipment": [{"id": i.id, "name": i.name, "quantity": i.quantity, "cost": _mj(i.cost),
                       "acquired_on": i.acquired_on.isoformat() if i.acquired_on else None, "note": i.note or "",
                       "months": gear_stats[i.id]["months"], "months_left": gear_stats[i.id]["months_left"],
                       "years": round(gear_stats[i.id]["months"] / 12, 1), "per_month": _mj(gear_stats[i.id]["per_month"]),
                       "used": _mj(gear_stats[i.id]["used"]), "value": _mj(gear_stats[i.id]["value"])}
                      for i in gear],
    }


def _run_json(run):
    """A production run, for the desktop app."""
    return {"no": run.txn_no, "date": run.occurred_on.isoformat(), "product_id": run.product_id, "ref": run.product.sku,
            "name": run.product.name, "batches": run.batches, "made": run.made, "spoiled": run.spoiled, "good": run.good,
            "labour_cost": _mj(run.labour_cost), "other_cost": _mj(run.other_cost), "other_note": run.other_note or "", "note": run.note or "",
            "unit_cost": _mj(run.unit_cost), "total": _mj(run.total_cost), "by": run.user.full_name if run.user else "",
            "cancelled": run.cancelled_at is not None,
            "used": [{"product_id": u.product_id, "name": u.product.name if u.product else "", "planned": u.planned,
                      "quantity": u.quantity, "cost": _mj(u.cost)} for u in run.used]}


def _draft_json(d):
    """A recipe's run in progress (Make, step by step): the steps done (locked) and what they hold; from step 3 on, what
    one costs and the price it suggests (make_steps.costing)."""
    if d is None:
        return None
    from app.routes.business.stock import make_steps

    out = {"done": d.done, "batches": d.batches, "lines": [{"product_id": p, "quantity": q} for p, q in d.lines or []],
           "costs": [{"kind": k, "amount": _mj(a)} for k, a in d.costs or []], "made": d.made, "spoiled": d.spoiled,
           "occurred_on": d.occurred_on.isoformat() if d.occurred_on else None,
           "price": _mj(d.price) if d.price else None, "profit_pct": d.profit_pct}
    if d.done >= 3:
        c = make_steps.costing(d)
        out["costing"] = {"materials": _mj(c["materials"]), "extra": [{"kind": k, "amount": _mj(a)} for k, a in c["extra"].items()],
                          "batch": _mj(c["batch"]), "made": c["made"], "spoiled": c["spoiled"], "good": c["good"],
                          "each": _mj(c["each"]), "spoil_share": _mj(c["spoil_share"]), "overhead_pct": c["overhead_pct"],
                          "breakeven": _mj(c["breakeven"]), "keep_pct": c["keep_pct"], "vat_pct": c["vat_pct"],
                          "current": _mj(c["current"]), "suggested": _mj(c["suggested"]),
                          "twins": [{"price": _mj(p), "name": n} for p, n in c["twins"]], "next_twin": c["next_twin"]}
    return out


@bp.route("/manufacture")
def manufacture():
    """Manufacture (when Settings → Manufacturing is on), as on the website."""
    from app.routes.business.manufacture.routes import CANCEL_ROLE, MAKE_ROLE, PAGE_ROLE, RECIPE_ROLE, thread_links
    from app.routes.business.manufacture.page import ManufacturePage
    from app.routes.business.stock import make_steps, making
    from app.utils.money import decimals
    from app.utils.periods import DAY_PERIODS

    stop = _need(PAGE_ROLE, "Manufacture")
    if stop:
        return stop
    if not making.enabled(current_user.business):
        return error(404, "not_here", "Manufacturing is off (Settings → Manufacturing).")
    page = ManufacturePage(current_user, days=request.args.get("days"))
    report = page.report
    drafts = {d.recipe_id: d for d in make_steps.drafts(current_user.business_id)}
    return {
        "currency": _cur(), "decimals": decimals(_cur()), "days": page.days, "label": page.period_label,
        "periods": [{"key": k, "label": v} for k, v in DAY_PERIODS],
        "can_recipe": current_user.has_role(RECIPE_ROLE), "can_make": current_user.has_role(MAKE_ROLE),
        "admin": current_user.has_role(CANCEL_ROLE),
        "totals": {**report["totals"], "cost": _mj(report["totals"]["cost"]), "labour": _mj(report["totals"]["labour"]), "other": _mj(report["totals"]["other"])},
        "products": [{"id": r["product"].id, "name": r["product"].name, "unit": r["product"].unit, "runs": r["runs"], "made": r["made"],
                      "spoiled": r["spoiled"], "good": r["good"], "spoiled_pct": r["spoiled_pct"],
                      "unit_cost": _mj(r["unit_cost"]), "price": _mj(r["product"].selling_price),
                      "margin": _whole(r["margin"])} for r in report["products"]],
        "inputs": [{"id": i["product"].id, "name": i["product"].name, "unit": i["product"].unit, "planned": i["planned"], "used": i["used"],
                    "extra": i["extra"], "extra_pct": i["extra_pct"], "cost": _mj(i["cost"])} for i in report["inputs"]],
        "items": [{"id": p.id, "name": p.name, "sku": p.sku, "unit": p.unit, "quantity": p.quantity,
                   "cost": _mj(p.average_cost), "made": bool(p.made)} for p in page.products],
        # Make, step by step (stock/make_steps.py): the steps, the kinds of extra cost, each recipe's run in progress
        "product_types": _types_json(), "vat_registered": bool(current_user.business.company.vat_registered),
        "steps": list(make_steps.STEPS), "cost_kinds": list(make_steps.COST_KINDS), "asked_kinds": list(make_steps.ASKED_KINDS),
        "recipes": [{"ref": r.product.sku, "product_id": r.product_id, "name": r.product.name, "unit": r.product.unit,
                     "makes": r.makes, "note": r.note or "", "quantity": r.product.quantity,
                     "price": _mj(r.product.selling_price), "batch_cost": _mj(page.recipe_costs[r.id].batch_cost),
                     "item_cost": _mj(page.recipe_costs[r.id].item_cost),
                     "kept": page.recipe_costs[r.id].kept_percent,
                     "inputs": [{"product_id": i.product_id, "name": i.product.name, "unit": i.product.unit,
                                 "quantity": i.quantity} for i in r.inputs],
                     "draft": _draft_json(drafts.get(r.id)),
                     "used": making.used(r)} for r in page.recipes],              # locked: it made something
        "runs": [_run_json(run) for run in page.listed_runs],
        "links": thread_links(page.listed_runs),
    }


@bp.route("/stock/buy", methods=["POST"])
def buy_stock():
    """Buy stock: {"mode": "refill"|"new", "product_id" or "name" (+ "product_type": its id), "quantity", "unit_cost", "date", "notes"} — the
    website's Buy stock (it arrives in Bulk H/W and is recorded as an expense)."""
    from app.routes.business.notifications.services import sync_alerts
    from app.routes.business.stock.forms import BuyStockForm
    from app.routes.business.stock.routes import MANAGE_ROLE
    from app.routes.business.stock.services import StockError
    from app.routes.business.stock.services import buy_stock as save

    stop = _need(MANAGE_ROLE, "Buying stock")
    if stop:
        return stop
    data = _body()
    form = _form(BuyStockForm, {"mode": str(data.get("mode") or "refill"), "product_id": str(data.get("product_id") or ""),
                                "name": str(data.get("name") or ""), "quantity": str(data.get("quantity") or ""),
                                "unit_cost": str(data.get("unit_cost") or ""), "purchased_on": str(data.get("date") or ""),
                                "notes": str(data.get("notes") or "")})
    if not form.validate():
        return _invalid(form)
    ptype = None
    if form.mode.data == "new":            # a new product's type: required, it decides its tax (stock/types.py)
        from app.routes.business.stock import types
        from app.routes.business.stock.services import look_alike
        ptype, type_error = types.choose(current_user.business.company, data.get("product_type"))
        if type_error:
            db.session.rollback()
            return error(422, "invalid", type_error, fields={"product_type": type_error})
        similar = [] if str(data.get("checked_similar") or "") == "1" else look_alike(current_user.business_id,
                                                                                       form.name.data)
        if similar:                        # named like a product already here: refill it, or say it was checked
            return error(409, "similar", "This looks like a product you already have.",
                         similar=[{"id": p.id, "name": p.name, "sku": p.sku, "quantity": p.quantity} for p in similar])
    try:
        product, movement, is_new = save(current_user, mode=form.mode.data, product_id=form.product_id.data,
                                         name=form.name.data, quantity=form.quantity.data, unit_cost=form.unit_cost.data,
                                         purchased_on=form.purchased_on.data, notes=form.notes.data, ptype=ptype)
    except StockError as exc:
        db.session.rollback()
        field = "name" if form.mode.data == "new" else "product_id"
        return error(422, "invalid", str(exc), fields={field: str(exc)})
    audit("stock_purchase", f"{product.sku} +{movement.quantity} @ {movement.unit_cost} (desktop app)")
    sync_alerts(current_user.business_id)
    db.session.commit()
    message = (f"Added {product.name} ({product.sku}) — {product.quantity:,} in stock." if is_new else
               f"Bought {movement.quantity:,} {product.name} — {product.quantity:,} in stock now.")
    return {"ok": True, "message": message + " It is waiting in Bulk H/W: move it to its place."}


# ================================================================ Finance

@bp.route("/finance")
def finance():
    from app.models import SalaryPayment
    from app.models.business.finance import EXPENSE_CATEGORIES, INCOME_CATEGORIES, KIND_LABELS
    from app.models.business.payroll import period_label, shift_period
    from app.routes.business.finance.page import KINDS, FinancePage
    from app.routes.business.finance.routes import SOURCE_PAGES, SOURCES
    from app.routes.business.finance.services import salary_modal_context
    from app.routes.business.rentals.services import EXPENSE_CHOICES, overview
    from app.routes.business.seen.services import marks, tx_key
    from app.utils.periods import DAY_PERIODS

    stop = _need(Role.MANAGER, "Finance")
    if stop:
        return stop
    page = FinancePage(current_user, period=request.args.get("period"), kind=request.args.get("kind"),
                       search_text=request.args.get("q"))
    admin, bid = page.is_admin, current_user.business_id
    rows = page.listed_transactions

    seen = marks(bid, [tx_key(t) for t in rows])
    pays = {p.id: p for p in scoped(SalaryPayment).filter(SalaryPayment.id.in_(
        [t.source_id for t in rows if t.source == "salary_payment" and t.source_id]))}
    salary = salary_modal_context(bid)
    this_key_ = page.this_month_key
    rental_items = overview(bid)[0]

    def row(t):
        key = tx_key(t)
        out = {"id": t.id, "date": t.occurred_on.isoformat(), "number": t.txn_no or "", "kind": t.kind,
               "kind_label": KIND_LABELS.get(t.kind, t.kind),
               "category": t.category, "description": t.description, "source": SOURCES.get(t.source or "", ""),
               "party": t.party or "", "amount": _mj(t.amount), "seen": _seen(seen, *key), "seen_kind": key[0],
               "seen_id": key[1], "edit": None, "salary": None, "page": None, "locked": t.source == "owner"}
        if not admin:
            pass                                          # managers see every entry but change none
        elif t.source in (None, "", "manual", "rental"):
            out["edit"] = True
        elif t.source == "salary_payment" and pays.get(t.source_id):
            p = pays[t.source_id]
            out["salary"] = {"id": p.id, "label": f"{p.employee_name} · {p.period_label} · salary {fmt(p.basic, _cur())} {_cur()}",
                             "basic": _mj(p.basic), "bonus": _mj(p.bonus), "date": p.paid_on.isoformat()}
        elif t.source != "owner":
            out["page"] = {"sales.index": "sales", "stock.index": "stock", "manufacture.index": "manufacture"}.get(
                SOURCE_PAGES.get(t.source, ("stock.index",))[0], "stock")
        return out

    pl = page.profit_and_loss
    cap = page.loss_we_can_afford
    totals, counts = page.totals, page.count_by_kind
    return {
        "currency": _cur(), "period": page.period, "period_text": page.period_text, "kind": page.kind,
        "q": page.search_text, "close_match": getattr(page, "close_match", False),
        "periods": [{"key": k, "label": label} for k, label in DAY_PERIODS],
        "kinds": [{"key": k, "label": label, "count": counts.get(k, 0)} for k, label in KINDS],
        "kpis": {"income": _mj(totals["sale"]["amount"] + totals["income"]["amount"]),
                 "income_count": totals["sale"]["count"] + totals["income"]["count"],
                 "sales": _mj(totals["sale"]["amount"]), "other_income": _mj(totals["income"]["amount"]),
                 "expense": _mj(totals["expense"]["amount"]), "expense_count": totals["expense"]["count"],
                 "salary": _mj(totals["salary"]["amount"]), "net": _mj(page.net_cash_flow),
                 "stock": _mj(totals["stock"]["amount"]), "stock_count": totals["stock"]["count"],
                 "property": _mj(totals["property"]["amount"]), "property_count": totals["property"]["count"],
                 "financing": _mj(page.tab_total("financing")["amount"]), "financing_count": page.tab_total("financing")["count"],
                 "refunds": _mj(page.tab_total("refund")["amount"]), "refund_count": page.tab_total("refund")["count"],
                 "money_in": _mj(page.money_in_total), "money_out": _mj(page.money_out_total),
                 "staff": page.salaried_staff,
                 "paid_this_month": page.staff_paid_this_month, "this_month_label": page.this_month_label},
        "pl": {"sales": _mj(pl["sales"]), "returns": _mj(pl["returns"]), "tax_inside": _mj(pl["tax_inside"]),
               "cogs": _mj(pl["cogs"]), "gross": _mj(pl["gross"]),
               "gross_margin": pl["gross_margin"], "other_income_total": _mj(pl["other_income_total"]),
               "running_total": _mj(pl["running_total"]), "salaries": _mj(pl["salaries"]), "net": _mj(pl["net"]),
               "net_margin": pl["net_margin"],
               "other_income": [{"name": n, "amount": _mj(a)} for n, a in pl["other_income"]],
               "running": [{"name": n, "amount": _mj(a)} for n, a in pl["running"]]},
        "admin": admin,
        "capacity": ({"configured": cap["configured"], "status": cap.get("status"),
                      "cash": _mj(cap.get("cash")) if cap["configured"] else None,
                      "affordable": _mj(cap.get("affordable")) if cap["configured"] else None,
                      "burn": _mj(cap["burn"]), "runway_months": cap.get("runway_months"),
                      "used_pct": cap.get("used_pct"), "window_label": cap["window_label"],
                      **_capacity_details(cap)} if cap is not None else None),
        "product_profit": [{"name": r["name"], "quantity": r["quantity"], "revenue": _mj(r["revenue"]),
                            "profit": _mj(r["profit"]), "margin": r["margin"]}
                           for r in page.profit_of_each_product],
        "money_in": [{"name": n, "amount": _mj(a)} for n, a in page.money_in],
        "money_out": [{"name": n, "amount": _mj(a)} for n, a in page.money_out],
        "transactions": [row(t) for t in rows],
        "categories": {"income": INCOME_CATEGORIES, "expense": EXPENSE_CATEGORIES,
                       "all": list(dict.fromkeys(INCOME_CATEGORIES + EXPENSE_CATEGORIES))},
        "salary": {"staff": salary["salary_staff"], "paid": salary["salary_paid"],
                   "periods": [{"key": k_, "label": period_label(k_)}
                               for k_ in (this_key_, shift_period(this_key_, -1), shift_period(this_key_, 1))]},
        "rentals": [{"id": i.id, "name": i.name, "active": i.is_active} for i in rental_items],
        "rental_categories": list(EXPENSE_CHOICES),
        "owners": _owners_json() if admin else None,
    }


def _owners_json():
    """Finance → Owners (administrators), as on the website (finance/owners.py): each owner with what they put
    in and took out, money waiting for a decision, undo requests and the recent money."""
    from app.routes.business.finance.owners import owner_money_context

    ctx = owner_money_context(current_user.business)
    kinds = ctx["out_kinds"]
    rows = []
    for r in ctx["owner_rows"]:
        link = r["link"]
        rows.append({
            "code": link.code, "name": link.person_name, "put_in": _mj(r["put_in"]), "taken_out": _mj(r["taken_out"]),
            "since": link.decided_at.date().isoformat() if link.decided_at else None, "personal": link.has_personal,
            "waiting": [{"code": t.code, "direction": t.direction, "amount": _mj(t.business_amount),
                         "by_business": t.status == "waiting_person",
                         "date": t.happened_on.isoformat() if t.happened_on else None,
                         "person_amount": float(t.person_amount) if t.person_amount is not None else None,
                         "person_currency": t.person_currency, "note": t.note or "",
                         "kind": "Owner investment" if t.direction == "in" else kinds.get(t.kind, t.kind)}
                        for t in r["waiting"]],
            "undo_asks": [{"code": t.code, "amount": _mj(t.business_received or t.business_amount),
                           "date": t.happened_on.isoformat() if t.happened_on else None, "reason": t.undo_reason or ""}
                          for t in r["undo_asks"] if t.undo_asked_by == "person"],
            "recent": [{"code": t.code, "date": t.happened_on.isoformat() if t.happened_on else None,
                        "kind": "Owner investment" if t.direction == "in" else kinds.get(t.kind, t.kind),
                        "amount": _mj(t.business_received or t.business_amount),
                        "undo_asked": bool(t.undo_waiting and t.undo_asked_by == "business"), "both": t.person_id is not None,
                        "can_undo": bool(ctx["can_undo"](t))} for t in r["recent"]],
        })
    return {"rows": rows, "kinds": [{"key": k, "label": v} for k, v in kinds.items()], "undo_days": ctx["undo_days"],
            "today": ctx["today_iso"]}


def _money(kind):
    from app.routes.business.finance.forms import money_form
    from app.routes.business.finance.services import record_money
    from app.routes.business.notifications.services import sync_alerts

    # expenses: managers too; income: administrators
    stop = _need(Role.ADMIN if kind == "income" else Role.MANAGER, "Finance")
    if stop:
        return stop
    data = _body()
    form = money_form(kind, fresh=True)
    form = type(form)(formdata=MultiDict({
        f"{kind}-amount": str(data.get("amount") or ""), f"{kind}-occurred_on": str(data.get("date") or ""),
        f"{kind}-category": str(data.get("category") or ""), f"{kind}-party": str(data.get("party") or ""),
        f"{kind}-description": str(data.get("description") or ""),
        f"{kind}-useful_months": str(data.get("useful_months") or "")}), prefix=kind, meta={"csrf": False})
    fresh = money_form(kind, fresh=True)
    form.category.choices = fresh.category.choices
    if not form.validate():
        return error(422, "invalid", next(iter(_errors(form).values()), "Some details need fixing."),
                     fields={k.removeprefix(f"{kind}-"): v for k, v in _errors(form).items()})
    from app.routes.business.finance.services import FinanceError

    try:
        tx = record_money(current_user, kind, amount=form.amount.data, category=form.category.data,
                          description=form.description.data, party=form.party.data, occurred_on=form.occurred_on.data,
                          useful_months=form.useful_months.data)
    except FinanceError as exc:
        db.session.rollback()
        return error(422, "invalid", str(exc))
    audit(f"{kind}_recorded", f"{tx.description} {tx.amount} (desktop app)")
    sync_alerts(current_user.business_id)
    db.session.commit()
    from app.models.business.finance import KIND_LABELS

    return {"ok": True, "message": f"{KIND_LABELS.get(tx.kind, 'Entry')} saved — {fmt(tx.amount, _cur(), True)}."}


@bp.route("/finance/income", methods=["POST"])
def finance_income():
    return _money("income")


@bp.route("/finance/expense", methods=["POST"])
def finance_expense():
    return _money("expense")
