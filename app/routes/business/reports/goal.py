"""Reports → Financial goal (administrators): a business's profit goal and its plan (app/utils/goal_plan.py): make X of net profit by a date. What it
makes a month now (the last full months), which running costs can give way (never salaries, taxes, insurance,
loan interest or marketing, which brings the sales), and the sales — or prices — that would make up the rest."""
from datetime import date, timedelta

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import BusinessGoal, Role
from app.routes.business.reports import bp
from app.utils import goal_plan, money
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import for_business
from app.utils.timezones import business_today

MONTHS = 3
# running cost category → (kind, the most a plan may cut)
KINDS = {
    "Office supplies": ("want", 0.3), "Other": ("want", 0.3),
    "Rent & utilities": ("trim", 0.1), "Transport & fuel": ("trim", 0.15), "Repairs & maintenance": ("trim", 0.1),
    "Marketing": ("need", 0), "Taxes & fees": ("need", 0), "Insurance": ("need", 0), "Loan interest": ("need", 0),
    "Depreciation": ("need", 0),
}
SALARIES = "Salaries"


class GoalError(ValueError):
    pass


def active(business_id):
    return (for_business(BusinessGoal, business_id).filter(BusinessGoal.completed_on.is_(None))
            .order_by(BusinessGoal.id.desc()).first())


def save(user, amount, target_date):
    problem = goal_plan.deadline_error(business_today(user.business), target_date)
    if problem:
        raise GoalError(problem)
    if not amount or amount <= 0:
        raise GoalError("Enter the profit to reach, more than 0.")
    goal = active(user.business_id)
    if goal is None:
        goal = BusinessGoal(business_id=user.business_id, started_on=business_today(user.business), created_by_id=user.id)
        db.session.add(goal)
    goal.amount, goal.target_date = amount, target_date
    return goal


def _months_back(today, n):
    y, m, out = today.year, today.month, []
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(date(y, m, 1))
    return out[::-1]


def monthly(business_id, today):
    """(profit summary a month, months counted): the last 3 full months with any sale or entry (a new business:
    this month so far, as at least 30 days)."""
    from app.models import Sale, Transaction
    from app.routes.business.finance.profit import profit_summary
    from sqlalchemy import func

    firsts = [d for d in (for_business(Sale, business_id).with_entities(func.min(Sale.sold_on)).scalar(),
                          for_business(Transaction, business_id).with_entities(func.min(Transaction.occurred_on)).scalar())
              if d]
    if not firsts:
        return None, 0
    first = min(firsts)
    full = [m for m in _months_back(today, MONTHS) if m >= first.replace(day=1)]
    if full:
        since, until, months = full[0], today.replace(day=1), len(full)
    else:
        since, until = today.replace(day=1), today + timedelta(days=1)
        months = max(30, (today - max(since, first)).days + 1) / goal_plan.DAYS_A_MONTH
    s = profit_summary(business_id, since, until)
    per = lambda v: v / months
    return {"sales": per(s["sales"]), "cogs": per(s["cogs"]), "gross": per(s["gross"]), "other": per(s["other_income_total"]),
            "running": [(c, per(a)) for c, a in s["running"]], "salaries": per(s["salaries"]),
            "net": per(s["net"]), "margin": (s["gross"] / s["sales"]) if s["sales"] > 0 else None}, len(full)


def plan(business):
    """The plan for the active goal, or None. Progress: the net profit made since the goal was set."""
    from app.routes.business.finance.profit import profit_summary

    goal = active(business.id)
    if goal is None:
        return None
    today = business_today(business)
    progress = profit_summary(business.id, goal.started_on, today + timedelta(days=1))["net"]
    m, months = monthly(business.id, today)
    m = m or {"sales": 0, "cogs": 0, "gross": 0, "other": 0, "running": [], "salaries": 0, "net": 0, "margin": None}
    lines = [goal_plan.Line(c, a, *KINDS.get(c, ("trim", 0.1))) for c, a in m["running"] if a > 0]
    if m["salaries"] > 0:
        lines.append(goal_plan.Line(SALARIES, m["salaries"], "need", 0))
    p = goal_plan.make(today, goal.target_date, goal.amount, progress, m["gross"] + m["other"], lines)
    p.goal, p.progress, p.months_counted, p.month = goal, progress, months, m
    p.pct = max(0, min(100, progress / goal.amount * 100)) if goal.amount else 0
    # what would make up the rest: more sales at today's gross margin, or prices that much higher
    p.extra_sales = p.extra_income / m["margin"] if p.extra_income and m["margin"] and m["margin"] > 0 else None
    p.price_rise = p.extra_income / m["sales"] if p.extra_income and m["sales"] > 0 else None
    p.sales_rise = p.extra_sales / m["sales"] if p.extra_sales and m["sales"] > 0 else None
    return p


def _month_end(first):
    return (first.replace(day=28) + timedelta(days=4)).replace(day=1)


def recent(business_id, today):
    """The last 3 full months and this month so far, each as it was: [{month, sales, gross, margin, other, running,
    salaries, net, partial}], oldest first."""
    from app.routes.business.finance.profit import profit_summary

    rows = []
    for first in _months_back(today, MONTHS) + [today.replace(day=1)]:
        partial = first == today.replace(day=1)
        s = profit_summary(business_id, first, today + timedelta(days=1) if partial else _month_end(first))
        rows.append({"month": first, "partial": partial, "sales": s["sales"], "gross": s["gross"],
                     "margin": s["gross_margin"], "other": s["other_income_total"], "running": s["running_total"],
                     "salaries": s["salaries"], "net": s["net"]})
    return rows


CHECKPOINTS_AHEAD = 6


def checkpoints(business_id, goal, today):
    """Month by month from the goal's first month: where the total should be on a straight line to the goal
    (on_plan), and — for the months gone by — the profit made and the total so far. Then the next months ahead."""
    from app.routes.business.finance.profit import profit_summary

    span = max((goal.target_date - goal.started_on).days, 1)
    on_plan = lambda d: goal.amount * min(max((d - goal.started_on).days, 0) / span, 1)
    rows, total, first = [], 0, goal.started_on.replace(day=1)
    while first <= goal.target_date and len(rows) < 120:
        end = min(_month_end(first), goal.target_date + timedelta(days=1))
        past = first <= today
        row = {"month": first, "on_plan": on_plan(end - timedelta(days=1)), "made": None, "total": None,
               "current": first == today.replace(day=1), "last": end > goal.target_date}
        if past:
            made = profit_summary(business_id, max(first, goal.started_on), min(end, today + timedelta(days=1)))["net"]
            total += made
            row.update(made=made, total=total, behind=total < on_plan(min(end, today + timedelta(days=1)) - timedelta(days=1)))
        rows.append(row)
        if not past and sum(1 for r in rows if r["made"] is None) >= CHECKPOINTS_AHEAD:
            break
        first = _month_end(first)
    return rows


# ---------------------------------------------------------------- the page and its forms

@bp.route("/goal/")
@require_role(Role.ADMIN)
def goal_page():
    business = current_user.business
    today = business_today(business)
    p = plan(business)
    return render_template(
        "business/reports/goal.html", page_title="Financial goal", plan=p, goal=p.goal if p else None,
        recent=recent(business.id, today), checks=checkpoints(business.id, p.goal, today) if p else [],
        goal_dates=((today + timedelta(days=28)).isoformat(), (today + timedelta(days=int(30 * 365.25))).isoformat()),
        reached=for_business(BusinessGoal, business.id).filter(BusinessGoal.completed_on.isnot(None))
        .order_by(BusinessGoal.completed_on.desc()).limit(5).all())


@bp.route("/goal", methods=["POST"])
@require_role(Role.ADMIN)
def save_goal():
    """Set or change the profit goal: the amount and the date to reach it by."""
    back = url_for("reports.goal_page")
    try:
        amount = money.parse(request.form.get("amount") or "", current_user.business.currency)
        when = date.fromisoformat(request.form.get("target_date") or "")
    except ValueError:
        flash("Enter the profit to reach and the date to reach it by.", "error")
        return redirect(back)
    try:
        g = save(current_user, amount, when)
    except GoalError as exc:
        flash(str(exc), "error")
        return redirect(back)
    audit("business_goal", f"{g.amount} by {g.target_date}")
    db.session.commit()
    flash("Goal saved: the plan below shows how to reach it.", "success")
    return redirect(back)


@bp.route("/goal/end", methods=["POST"])
@require_role(Role.ADMIN)
def end_goal():
    """Done (reached) or removed: the goal stops; a reached one is kept with its date."""
    g = active(current_user.business_id)
    if g is not None:
        if request.form.get("action") == "done":
            g.completed_on = business_today(current_user.business)
            flash("Goal reached and kept. Set the next one when you are ready.", "success")
        else:
            db.session.delete(g)
            flash("Goal removed.", "success")
        audit("business_goal_end", request.form.get("action") or "remove")
        db.session.commit()
    return redirect(url_for("reports.goal_page"))
