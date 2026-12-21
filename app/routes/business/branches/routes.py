"""Branches for the people who work in more than one (and administrators): which branch after signing in, switching,
and the All branches summary (administrators). See app/utils/branch_access.py."""

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models.business.finance import MONEY_IN_KINDS, MONEY_OUT_KINDS
from app.models import Product, Role, Sale, Transaction
from app.routes.business.branches import bp
from app.utils import branch_access, branches
from app.utils.audit import audit
from app.utils.periods import month_start, next_month_start
from app.utils.permissions import business_login_required, require_role
from app.utils.security import safe_next_url
from app.utils.timezones import business_today


def _find(slug):
    company = current_user.business.company
    branch = branches.find(company, slug)
    return branch or abort(404)


@bp.route("/choose")
@business_login_required
def choose():
    """Which branch? (after signing in, for someone who works in more than one)."""
    here = branch_access.places(current_user)
    if len(here) <= 1:
        return redirect(url_for("home"))
    return render_template("business/branches/choose.html", places=here, company=current_user.business.company,
                           next=safe_next_url(request.args.get("next")), page_title="Which branch?")


@bp.route("/go/<slug>", methods=["POST"])
@business_login_required
def go(slug):
    """Work in that branch now (no password again): the pages show its stock, sales and money."""
    branch = _find(slug)
    row = branch_access.go(current_user._get_current_object(), branch)
    if row is None:
        abort(404)
    audit("branch_switched", branch.branch_key, user=row)
    db.session.commit()
    flash(f"You are now in {branch.branch_label}.", "success")
    there = safe_next_url(request.form.get("next"))
    return redirect(there or url_for("home"))              # each role's start page


def _sum(query, column):
    return int(query.with_entities(func.coalesce(func.sum(column), 0)).scalar() or 0)


@bp.route("/all")
@require_role(Role.ADMIN)
def summary():
    """All branches, totals only (administrators): this month's sales and money, what customers still owe, stock."""
    company = current_user.business.company
    if not branch_access.is_company_admin(current_user.account):
        abort(404)
    today = business_today()
    rows, total = summary_rows(company, today)
    return render_template("business/branches/summary.html", rows=rows, total=total, company=company,
                           month_label=f"{today:%B %Y}", page_title="All branches",
                           page_detail=f"{len(rows)} branches · {today:%B %Y}")


def summary_rows(company, today):
    """([one row per branch], totals) for this month (the website's All branches and the desktop app's)."""
    from app.models import StockReturn

    start, end = month_start(today), next_month_start(today)
    rows = []
    for b in branches.every(company):
        sales = Sale.query.filter(Sale.business_id == b.id, Sale.sold_on >= start, Sale.sold_on < end)
        money = Transaction.query.filter(Transaction.business_id == b.id, Transaction.occurred_on >= start,
                                         Transaction.occurred_on < end)
        owed = Sale.query.filter(Sale.business_id == b.id, Sale.paid_amount < Sale.total)
        products = Product.query.filter(Product.business_id == b.id, Product.is_active.is_(True)).all()
        returned = _sum(StockReturn.query.filter(StockReturn.business_id == b.id, StockReturn.kind == "sale",
                                                 StockReturn.occurred_on >= start, StockReturn.occurred_on < end),
                        StockReturn.refund)                     # what customers brought back counts off sales
        rows.append({
            "branch": b, "here": b.id == current_user.business_id,
            "sales": _sum(sales, Sale.total) - returned, "orders": sales.count(),
            "money_in": _sum(money.filter(Transaction.kind.in_(MONEY_IN_KINDS)), Transaction.amount),
            "money_out": _sum(money.filter(Transaction.kind.in_(MONEY_OUT_KINDS)), Transaction.amount),
            "owed": _sum(owed, Sale.total) - _sum(owed, Sale.paid_amount),
            "stock": sum(p.stock_value for p in products), "low": sum(1 for p in products if p.is_low),
        })
    keys = ("sales", "orders", "money_in", "money_out", "owed", "stock", "low")
    total = {k: sum(r[k] for r in rows) for k in keys}
    return rows, total
