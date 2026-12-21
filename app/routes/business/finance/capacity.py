"""How much loss can the business afford?

    Net cash                = cash on hand − debts
    Minimum cash reserve    = reserve months × average monthly running costs and salaries
    Loss-absorbing capacity = net cash − minimum cash reserve
    Maximum affordable burn = capacity ÷ months to profitability
    Net burn rate           = average monthly (cash out − cash in), last 3 full months, owner & loans left out
    Headroom                = maximum affordable burn − net burn rate
    Cash runway             = net cash ÷ net burn rate

Burn is cash, not profit: cash is what runs out.
"""
from datetime import date, timedelta

from app.models import FinanceSettings, Product, Transaction
from app.models.business.finance import NO_CASH_KINDS, money_in
from app.routes.business.finance.profit import profit_summary
from app.utils.periods import month_start
from app.utils.tenant import for_business
from app.utils.money import round_to_whole_units
from app.utils.timezones import business_today

WINDOW_MONTHS = 3        # average over the last 3 complete months
DAYS_PER_MONTH = 30.44   # average month length, for a business younger than one full month


def _shift_months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def settings_for(business_id):
    return for_business(FinanceSettings, business_id).first()


def measurement_window(business_id, today):
    """(start, end_exclusive, months, label): the last 3 complete months, or less if the business is newer."""
    this_month = month_start(today)
    start = _shift_months(this_month, -WINDOW_MONTHS)
    first = (for_business(Transaction, business_id).with_entities(Transaction.occurred_on)
             .order_by(Transaction.occurred_on).first())
    if first and month_start(first[0]) > start:
        start = month_start(first[0])
    months = (this_month.year - start.year) * 12 + this_month.month - start.month
    if months >= 1:
        label = f"average of the last {months} full month{'s' if months > 1 else ''}"
        return start, this_month, months, label
    # Younger than one complete month: use this month so far, scaled to a month
    days = (today - this_month).days + 1
    return this_month, today + timedelta(days=1), days / DAYS_PER_MONTH, f"based on this month so far ({days} day{'s' if days > 1 else ''})"


def loss_capacity(business_id, today=None):
    today = today or business_today()
    settings = settings_for(business_id)
    start, end, months, window_label = measurement_window(business_id, today)

    # operations only: owner & loans would hide a burn
    cash_in = cash_out = running = salaries = 0
    rows = (for_business(Transaction, business_id)
            .filter(Transaction.occurred_on >= start, Transaction.occurred_on < end)
            .with_entities(Transaction.kind, Transaction.amount))
    for kind, amount in rows:
        if kind in ("fin_in", "fin_out") or kind in NO_CASH_KINDS:
            continue
        if money_in(kind):
            cash_in += amount
        else:
            cash_out += amount
        if kind == "salary":
            salaries += amount
        elif kind == "expense":
            running += amount
    burn = (cash_out - cash_in) / months                 # > 0: burning cash
    avg_operating = (running + salaries) / months
    avg_net_profit = profit_summary(business_id, start, end)["net"] / months

    stock_value = sum(p.stock_value for p in for_business(Product, business_id).filter_by(is_active=True))
    result = {
        "window_label": window_label, "months_measured": months,
        "burn": round_to_whole_units(burn), "avg_cash_in": round_to_whole_units(cash_in / months), "avg_cash_out": round_to_whole_units(cash_out / months),
        "avg_operating": round_to_whole_units(avg_operating), "avg_net_profit": round_to_whole_units(avg_net_profit),
        "avg_running": round_to_whole_units(running / months), "avg_salaries": round_to_whole_units(salaries / months),
        "window_start": start, "window_end": end - timedelta(days=1),
        "stock_value": stock_value, "settings": settings, "configured": settings is not None,
    }
    if settings is None:
        return result

    # cash counted, plus entries recorded since (dated before the count: already in the counted cash)
    cash, debts = settings.cash_on_hand, settings.debts
    in_since = out_since = 0
    counted_on = settings.cash_set_at.date() if settings.cash_set_at else None
    later = (for_business(Transaction, business_id).filter(Transaction.created_at > settings.cash_set_at,
                                                           *([Transaction.occurred_on >= counted_on] if counted_on else []))
             .with_entities(Transaction.kind, Transaction.category, Transaction.amount))
    for kind, category, amount in later:
        if kind in NO_CASH_KINDS:
            continue
        if money_in(kind):
            in_since += amount
        else:
            out_since += amount
        if category == "Loan received":
            debts += amount
        elif category == "Loan repayment":
            debts -= amount
    debts = max(debts, 0)
    cash += in_since - out_since
    net_cash = cash - debts
    reserve = round_to_whole_units(settings.reserve_months * avg_operating)
    capacity = net_cash - reserve
    affordable = max(capacity, 0) / settings.target_months
    headroom = affordable - burn

    if burn <= 0:
        status = "positive"
    elif capacity <= 0:
        status = "critical"          # into the safety reserve
    elif burn > affordable:
        status = "over"
    else:
        status = "within"

    runway = net_cash / burn if burn > 0 and net_cash > 0 else (0 if burn > 0 else None)
    reserve_in = capacity / burn if burn > 0 and capacity > 0 else (0 if burn > 0 else None)
    result.update({
        "cash": cash, "debts": debts, "cash_counted": settings.cash_on_hand, "debts_counted": settings.debts,
        "in_since": in_since, "out_since": out_since, "net_cash": net_cash, "reserve": reserve, "capacity": capacity,
        "affordable": round_to_whole_units(affordable), "headroom": round_to_whole_units(headroom), "status": status,
        "runway_months": runway, "reserve_in_months": reserve_in,
        "runway_until": _months_from(today, runway), "reserve_until": _months_from(today, reserve_in),
        "used_pct": min(100, burn * 100 / affordable) if affordable > 0 and burn > 0 else (100 if burn > 0 else 0),
    })
    return result


def _months_from(today, months):
    if months is None:
        return None
    return today + timedelta(days=round(months * DAYS_PER_MONTH))
