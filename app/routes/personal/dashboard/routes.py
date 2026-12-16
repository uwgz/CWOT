"""Dashboard: net worth, the goal, income vs expenses and where the money comes from and goes."""
from flask import render_template
from flask_login import current_user

from app.routes.personal.dashboard import bp
from app.routes.personal.dashboard import services
from app.routes.personal.transactions import services as transactions
from app.utils.currency import base_currency, rates_to_base
from app.utils.permissions import personal_login_required

# up to this many transactions in 6 months each is its own point on the chart; more are added up per month
TX_POINT_LIMIT = 50


@bp.route("")
@personal_login_required
def index():
    transactions.run_due_recurring(current_user)
    s = services.summary(current_user)
    top = sorted(s["cats"].items(), key=lambda x: -x[1])[:6]
    src = sorted(s["incats"].items(), key=lambda x: -x[1])[:6]
    pts = s["points"]
    by_tx = 0 < len(pts) <= TX_POINT_LIMIT
    if by_tx:  # one point per date, oldest first; a date with only expenses has income 0, and the other way round
        per_day = {}
        for d, v in pts:
            inc_d, exp_d = per_day.get(d, (0.0, 0.0))
            per_day[d] = (inc_d + v, exp_d) if v > 0 else (inc_d, exp_d - v)
        labels = sorted(per_day)
        income = [round(per_day[d][0], 2) for d in labels]
        expenses = [round(per_day[d][1], 2) for d in labels]
    else:      # one point per month
        labels = s["months"]
        income = [round(s["inc"][k], 2) for k in s["months"]]
        expenses = [round(s["exp"][k], 2) for k in s["months"]]
    chart = dict(byTx=by_tx, labels=labels, income=income, expenses=expenses,
                 catLabels=[k for k, _ in top], catValues=[round(v, 2) for _, v in top],
                 srcLabels=[k for k, _ in src], srcValues=[round(v, 2) for _, v in src],
                 accts=[dict(name=x["name"], type=x["type"], base=round(x["base"], 2)) for x in s["accts"]],
                 balances=[round(x["base"], 2) for x in s["accts"]], base=base_currency())

    from app.utils import fx

    used = fx.used_by(current_user)                  # the rates behind the totals, shown under Holdings by currency
    return render_template("personal/dashboard/index.html", s=s, recent=transactions.all_tx(current_user, limit=8),
                           rates=rates_to_base(), base=base_currency(), chart=chart,
                           fx=used, fx_report=fx.report_link(current_user, used))