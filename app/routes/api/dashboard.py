"""GET /api/v1/dashboard?days=7: the website's Dashboard figures (money for administrators), in normal units."""
from flask import request
from flask_login import current_user

from app.models import Role
from app.routes.api import bp, error
from app.utils.money import major_number

MONEY_SERIES = ("sales", "income", "out", "profit")


@bp.route("/dashboard")
def dashboard():
    from app.routes.business.dashboard.services import DEFAULT_RANGE, RANGE_KEYS, dashboard_data
    from app.utils.greeting import greeting

    if not current_user.has_role(Role.MANAGER):
        return error(403, "forbidden", "The Dashboard is for managers and administrators.")
    admin = current_user.has_role(Role.ADMIN)
    days = request.args.get("days", DEFAULT_RANGE, type=int)
    d = dashboard_data(current_user.business_id, days=days if days in RANGE_KEYS else DEFAULT_RANGE,
                       include_money=admin)
    cur = current_user.business.currency

    def money(v):
        return None if v is None or not admin else major_number(v, cur)

    def rnd(v):
        return None if v is None else round(v, 1)

    chart = {k: ([major_number(x, cur) for x in vals] if k in MONEY_SERIES and vals is not None else vals)
             for k, vals in d["chart"].items() if k not in ("labels", "span")}
    payroll = d["payroll"]
    out = {
        "currency": cur, "money": admin,
        "days": d["days"], "ranges": [{"days": k, "label": label} for k, label in d["ranges"]],
        "range_label": d["range_label"], "compare_text": d["compare_text"], "group": d["group"],
        "greeting": greeting(current_user),
        "month_label": d["month_label"],
        "kpis": {
            "sales": major_number(d["sales"], cur), "sales_change": rnd(d["sales_change"]),
            "orders": d["orders"], "orders_last": d["orders_last"],
            "profit": money(d["profit"]), "profit_change": rnd(d["profit_change"]) if admin else None,
            "profit_margin": rnd(d["profit_margin"]) if admin else None,
            "income": money(d["income"]), "income_change": rnd(d["income_change"]) if admin else None,
            "money_out": money(d["money_out"]), "money_out_change": rnd(d["money_out_change"]) if admin else None,
            "net": money(d["net"]), "net_last": money(d["net_last"]),
            "employees": d["employees"],
        },
        "chart": {"labels": d["chart"]["labels"], "span": d["chart"].get("span"), **chart},
        "out_categories": [{"name": n, "amount": major_number(a, cur)} for n, a in d["out_categories"]] if admin else [],
        "low_stock": [{"sku": p.sku, "name": p.name, "quantity": p.quantity, "min_level": p.min_level, "unit": p.unit}
                      for p in d["low"]],
        "watch": [{"sku": p.sku, "name": p.name, "quantity": p.quantity, "min_level": p.min_level, "unit": p.unit,
                   "low": p.is_low} for p in d["watch"]],
        "payroll": None if not payroll else {
            "paid": major_number(payroll["paid_amount"], cur), "paid_count": payroll["paid_count"],
            "staff_count": payroll["staff_count"], "remaining": major_number(payroll["remaining"], cur),
            "unpaid": payroll["unpaid"]},
        "recent_sales": [{"number": s.invoice_no, "customer": s.customer_name, "date": s.sold_on.isoformat(),
                          "total": major_number(s.total, cur), "pending": major_number(s.pending, cur),
                          "items": s.items_summary, "notes": s.notes or ""} for s in d["recent_sales"]],
    }
    out["goal"] = _goal(cur) if admin else None
    return out


@bp.route("/reports/goal")
def financial_goal():
    """Reports → Financial goal (administrators): the goal, its plan and the numbers behind it."""
    if not current_user.has_role(Role.ADMIN):
        return error(403, "forbidden", "The financial goal is for administrators.")
    return {"currency": current_user.business.currency, **_goal(current_user.business.currency, full=True)}


def _goal(cur, full=False):
    """The profit goal and its plan (reports/goal.py), in normal units: {"set": false, …} when there is none.
    full: also the average month, month by month, the last months and the goals reached (Reports)."""
    from datetime import timedelta

    from app.routes.business.reports import goal
    from app.utils.timezones import business_today

    today = business_today(current_user.business)
    base = {"min_date": (today + timedelta(days=28)).isoformat(),
            "max_date": (today + timedelta(days=int(30 * 365.25))).isoformat()}
    p = goal.plan(current_user.business)

    def m(v):
        return None if v is None else major_number(round(v), cur)

    extra = {}
    if full:
        from app.models import BusinessGoal
        from app.utils.tenant import for_business

        bid = current_user.business_id
        extra["recent"] = [{"month": r["month"].isoformat(), "partial": r["partial"], "sales": m(r["sales"]), "gross": m(r["gross"]),
                            "margin": round(r["margin"]) if r["margin"] is not None else None, "other": m(r["other"]),
                            "running": m(r["running"]), "salaries": m(r["salaries"]), "net": m(r["net"])}
                           for r in goal.recent(bid, today)]
        extra["reached"] = [{"amount": m(g.amount), "started_on": g.started_on.isoformat(), "completed_on": g.completed_on.isoformat()}
                            for g in for_business(BusinessGoal, bid).filter(BusinessGoal.completed_on.isnot(None))
                            .order_by(BusinessGoal.completed_on.desc()).limit(5)]
        if p is not None:
            mo = p.month
            extra["month"] = {"sales": m(mo["sales"]), "cogs": m(mo["cogs"]), "gross": m(mo["gross"]), "other": m(mo["other"]),
                              "margin": round(mo["margin"] * 100) if mo.get("margin") else None,
                              "running": [{"name": n, "amount": m(a)} for n, a in mo["running"] if a],
                              "salaries": m(mo["salaries"]), "net": m(mo["net"])}
            extra["checkpoints"] = [{"month": r["month"].isoformat(), "made": m(r["made"]), "total": m(r["total"]),
                                     "on_plan": m(r["on_plan"]), "current": r["current"], "last": r["last"],
                                     "behind": r.get("behind")} for r in goal.checkpoints(bid, p.goal, today)]
    if p is None:
        return {"set": False, **base, **extra}

    line = lambda x: {"name": x.name, "kind": x.kind, "monthly": m(x.monthly), "keep": m(x.keep), "cut": m(x.cut),
                      "max_cut": round(x.max_cut * 100)}
    return {
        "set": True, **base, **extra,
        "amount": major_number(p.goal.amount, cur), "target_date": p.goal.target_date.isoformat(),
        "started_on": p.goal.started_on.isoformat(), "progress": m(p.progress), "pct": round(p.pct, 1),
        "status": p.status, "months_left": round(p.months_left, 1), "months_counted": p.months_counted,
        "needed": m(p.needed), "pace": m(p.pace), "gap": m(p.gap),
        "eta": p.eta.isoformat() if p.eta else None, "eta_with_cuts": p.eta_with_cuts.isoformat() if p.eta_with_cuts else None,
        "reachable_by_deadline": m(p.reachable_by_deadline),
        "cuts": [line(x) for x in p.cuts], "cut_total": m(p.cut_total),
        "kept": [x.name for x in p.lines if x.kind == "need"],
        "extra_profit": m(p.extra_income), "extra_sales": m(p.extra_sales),
        "sales_rise": round(p.sales_rise * 100) if p.sales_rise else None,
        "price_rise": round(p.price_rise * 100, 1) if p.price_rise else None,
        "margin": round(p.month["margin"] * 100) if p.month.get("margin") else None,
    }
