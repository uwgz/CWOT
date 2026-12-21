"""Dashboard: the last 7 days (or 15, 30, 90, 120, 180, 365 days, or all time) at a glance. Money figures are for
administrators only. The chosen range is kept for the sign-in (no ?range= in the address)."""
from flask import redirect, render_template, request, session, url_for
from flask_login import current_user

from app.routes.business.dashboard import bp
from app.routes.business.dashboard.services import DEFAULT_RANGE, RANGE_KEYS, dashboard_data
from app.models import Role
from app.utils.money import major_number
from app.utils.permissions import require_role

MONEY_SERIES = ("sales", "income", "out", "profit")      # "orders" is a count


@bp.route("/")
@require_role(Role.MANAGER)
def index():
    show_money = current_user.has_role(Role.ADMIN)
    days = session.get("dash_range", DEFAULT_RANGE)
    data = dashboard_data(current_user.business_id, days=days if days in RANGE_KEYS else DEFAULT_RANGE,
                          include_money=show_money)
    # The charts (JavaScript) get amounts in normal units: 12.50, not 1250 cents
    cur = current_user.business.currency
    data["chart_js"] = {k: ([major_number(v, cur) for v in vals] if k in MONEY_SERIES and vals is not None else vals)
                        for k, vals in data["chart"].items()}
    data["out_categories_js"] = [(name, major_number(amount, cur)) for name, amount in data["out_categories"]]
    goal_plan = None
    if show_money:
        from app.routes.business.reports import goal

        goal_plan = goal.plan(current_user.business)
    return render_template(
        "business/dashboard/index.html",
        page_title="Dashboard",
        page_detail=data["range_label"],
        d=data,
        show_money=show_money,
        goal=goal_plan.goal if goal_plan else None,
        plan=goal_plan,
    )


@bp.route("/range", methods=["POST"])
@require_role(Role.MANAGER)
def set_range():
    """The range picked in the drop-down: kept for this sign-in, so the address stays /dashboard/."""
    days = request.form.get("range", type=int)
    session["dash_range"] = days if days in RANGE_KEYS else DEFAULT_RANGE
    return redirect(url_for("dashboard.index"))

