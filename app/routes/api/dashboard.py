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
    return {
        "currency": cur, "money": admin,
        "days": d["days"], "ranges": [{"days": k, "label": label} for k, label in d["ranges"]],
        "range_label": d["range_label"], "compare_text": d["compare_text"], "group": d["group"],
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
