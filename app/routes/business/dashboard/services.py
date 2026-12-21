"""Dashboard numbers: the last 7 … 365 days (today included) or everything, each compared with the same span just
before. The chart groups by day (≤ 31 days), week (≤ 200) or month, in Python."""
from collections import defaultdict
from datetime import timedelta

from app.models import Employee, Product, SalaryPayment, Sale, StockMovement, Transaction
from app.models.business.finance import NO_CASH_KINDS, money_in
from app.routes.business.finance.profit import profit_series
from app.models.business.payroll import MONTHS, period_key
from app.utils.periods import next_month_start
from app.utils.tenant import for_business
from app.utils.timezones import business_today

ALL = 0
YESTERDAY = -1
RANGES = [(1, "Today"), (YESTERDAY, "Yesterday"), (7, "7 days"), (15, "15 days"), (30, "30 days"), (90, "90 days"), (120, "120 days"), (180, "180 days"),
          (365, "365 days"), (ALL, "All time")]
RANGE_KEYS = {k for k, _ in RANGES}
DEFAULT_RANGE = 30


def first_day(business_id):
    """The first day anything was recorded (for "All time"), or None."""
    from app.extensions import db

    days = [db.session.query(db.func.min(col)).filter(model.business_id == business_id).scalar()
            for model, col in ((Sale, Sale.sold_on), (Transaction, Transaction.occurred_on),
                               (StockMovement, StockMovement.occurred_on))]
    days = [d for d in days if d]
    return min(days) if days else None


def date_range(days, today, first=None):
    """(start, end_exclusive, previous_start, previous_end, label, compare text) for the last `days` days
    (today included), or from `first` for All time (nothing before it to compare with)."""
    end = today + timedelta(days=1)
    if days == YESTERDAY:
        day = today - timedelta(days=1)
        return day, today, day - timedelta(days=1), day, f"Yesterday, {day:%b} {day.day}, {day.year}", "vs the day before"
    if days == ALL:
        start = min(first or today, today)
        return start, end, start, start, f"{start:%b} {start.day}, {start.year} – {today:%b} {today.day}, {today.year}", None
    start = end - timedelta(days=days)
    prev_start = start - timedelta(days=days)
    since = f"{start:%b} {start.day}" + (f", {start.year}" if start.year != today.year else "")
    label = f"{since} – {today:%b} {today.day}, {today.year}"
    if days == 1:
        return start, end, prev_start, start, f"Today, {today:%b} {today.day}, {today.year}", "vs yesterday"
    return start, end, prev_start, start, label, f"vs previous {days} days"


def grouping(start, end):
    """"day", "week" or "month": about 7 to 31 points on the chart."""
    n = (end - start).days
    return "day" if n <= 31 else "week" if n <= 200 else "month"


def buckets(group, start, end):
    """[(label, first_day, end_exclusive)] — days, weeks (from Monday) or months."""
    out = []
    if group == "day":
        d = start
        while d < end:
            out.append((f"{d:%b} {d.day}", d, d + timedelta(days=1)))
            d += timedelta(days=1)
    elif group == "week":
        d = start - timedelta(days=start.weekday())
        while d < end:
            first = max(d, start)
            out.append((f"{first:%b} {first.day}", first, min(d + timedelta(days=7), end)))
            d += timedelta(days=7)
    else:
        d = start
        while d < end:
            out.append((f"{MONTHS[d.month - 1][:3]} {str(d.year)[2:]}", d, min(next_month_start(d), end)))
            d = next_month_start(d)
    return out


def _span_label(first, last):
    """"Dec 2" + "Dec 8" → "Dec 2–8"; "Sep 26" + "Nov 26" → "Sep 26–Nov 26"."""
    a, b = first.split(" ", 1), last.split(" ", 1)
    if len(a) == 2 and len(b) == 2 and a[0] == b[0]:
        return f"{first}–{b[1]}"
    return f"{first}–{last}"


def squeeze_quiet(labels, chart):
    """Empty points: dropped at the end, two or more in a row squeezed into one ("Dec 2–8", shaded), one alone kept.
    chart["span"] = how many each point stands for. At least 2 points are kept."""
    keys = list(chart)
    empty = [not any(chart[k][i] for k in keys) for i in range(len(labels))]
    end = len(labels)
    while end > 2 and empty[end - 1]:
        end -= 1
    out_labels, out = [], {k: [] for k in keys}
    span = []
    i = 0
    while i < end:
        j = i
        while j < end and empty[j]:
            j += 1
        if j - i >= 2:                                    # a quiet stretch: one grey point for all of it
            out_labels.append(_span_label(labels[i], labels[j - 1]))
            for k in keys:
                out[k].append(0)
            span.append(j - i)
            i = j
            continue
        out_labels.append(labels[i])
        for k in keys:
            out[k].append(chart[k][i])
        span.append(1)
        i += 1
    if len(out_labels) < 2 and len(labels) >= 2:          # (too little to draw a line: show the first 2 as they are)
        return labels[:2], {**{k: chart[k][:2] for k in keys}, "span": [1, 1]}
    out["span"] = span
    return out_labels, out


def dashboard_data(business_id, days=DEFAULT_RANGE, today=None, include_money=True):
    days = days if days in RANGE_KEYS else DEFAULT_RANGE
    today = today or business_today()
    start, end, prev_start, prev_end, range_label, compare_text = date_range(
        days, today, first_day(business_id) if days == ALL else None)
    group = grouping(start, end)
    groups = buckets(group, start, end)
    starts = [g[1] for g in groups]

    def slot(d):
        """Index of the chart bucket for day d."""
        i = len(starts) - 1
        while i > 0 and d < starts[i]:
            i -= 1
        return i

    def in_now(d):
        return start <= d < end

    def in_prev(d):
        return prev_start <= d < prev_end

    n = len(groups)
    chart = {k: [0] * n for k in ("sales", "orders", "income", "out", "profit")}
    now = defaultdict(int)
    before = defaultdict(int)

    def add(d, key, amount, chart_key=None):
        if in_now(d):
            now[key] += amount
            if chart_key:
                chart[chart_key][slot(d)] += amount
        elif in_prev(d):
            before[key] += amount

    for sold_on, total in for_business(Sale, business_id).filter(Sale.sold_on >= prev_start).with_entities(Sale.sold_on, Sale.total):
        add(sold_on, "sales", total, "sales")
        add(sold_on, "orders", 1, "orders")
    from app.models import StockReturn                 # what customers brought back counts off sales (stock/returns.py)
    for occurred_on, refund in (for_business(StockReturn, business_id)
                                .filter(StockReturn.kind == "sale", StockReturn.occurred_on >= prev_start)
                                .with_entities(StockReturn.occurred_on, StockReturn.refund)):
        add(occurred_on, "sales", -(refund or 0), "sales")

    out_categories = defaultdict(int)
    if include_money:
        rows = (for_business(Transaction, business_id).filter(Transaction.occurred_on >= prev_start,
                                                               Transaction.kind.notin_(NO_CASH_KINDS))
                .with_entities(Transaction.kind, Transaction.category, Transaction.amount, Transaction.occurred_on))
        for kind, category, amount, occurred_on in rows:
            if money_in(kind):
                add(occurred_on, "income", amount, "income")
            else:
                add(occurred_on, "out", amount, "out")
                if in_now(occurred_on):
                    out_categories["Salaries" if kind == "salary" else category] += amount

        # profit per chart bucket, as in Profit & loss
        ends = starts[1:] + [end]
        series = profit_series(business_id, list(zip(starts, ends)) + [(start, end), (prev_start, prev_end)])
        chart["profit"] = [p["net"] for p in series[:-2]]

    labels, chart = squeeze_quiet(labels=[g[0] for g in groups], chart=chart)

    def change(key):
        return None if not before[key] else (now[key] - before[key]) * 100 / abs(before[key])

    net_now, net_before = now["income"] - now["out"], before["income"] - before["out"]
    if include_money:
        pl_now, pl_before = series[-2], series[-1]
    else:
        pl_now = pl_before = {"net": 0, "sales": 0, "other_income_total": 0, "gross": 0}
    profit_now, profit_before = pl_now["net"], pl_before["net"]

    employees = for_business(Employee, business_id).filter(Employee.status != "left").all()
    products = for_business(Product, business_id).filter_by(is_active=True).all()
    low = [p for p in products if p.is_low]
    watch = sorted(products, key=lambda p: (p.quantity / p.min_level) if p.min_level else 99)[:6]

    payroll = None
    this_period = period_key(today)
    if include_money:
        # paid once the whole monthly salary is paid; "Still to pay" is what's left of each current salary
        paid = for_business(SalaryPayment, business_id).filter(SalaryPayment.period == this_period).all()
        basic_paid = defaultdict(int)
        for p in paid:
            basic_paid[p.employee_id] += p.basic or 0
        salaried = [e for e in employees if (e.salary or 0) > 0]
        done = [e for e in salaried if basic_paid[e.id] >= e.salary]
        payroll = {
            "paid_amount": sum(p.net for p in paid),
            "paid_count": len(done),
            "staff_count": len(salaried),
            "remaining": sum(max(0, e.salary - basic_paid[e.id]) for e in salaried),
            "unpaid": [e.full_name + (" (part paid)" if basic_paid[e.id] else "") for e in salaried if e not in done],
        }

    if not include_money:
        for k in ("income", "out", "profit"):
            chart[k] = None
    return {
        "days": days, "ranges": RANGES, "range_label": range_label, "compare_text": compare_text, "group": group,
        "range_name": dict(RANGES)[days],
        "month_label": f"{MONTHS[today.month - 1]} {today.year}",
        "sales": now["sales"], "sales_change": change("sales"),
        "orders": now["orders"], "orders_last": before["orders"],
        "income": now["income"], "income_change": change("income"),
        "money_out": now["out"], "money_out_change": change("out"),
        "net": net_now, "net_last": net_before,
        "profit": profit_now, "profit_last": profit_before,
        "profit_change": None if not profit_before else (profit_now - profit_before) * 100 / abs(profit_before),
        "gross": pl_now["gross"],
        "profit_margin": (profit_now * 100 / (pl_now["sales"] + pl_now["other_income_total"]))
                         if pl_now["sales"] + pl_now["other_income_total"] else None,
        "employees": len(employees),
        "payroll_monthly": sum(e.salary for e in employees),
        "low": low,
        "watch": watch,
        "out_categories": sorted(out_categories.items(), key=lambda r: -r[1]),
        "payroll": payroll,
        "recent_sales": for_business(Sale, business_id).order_by(Sale.number.desc()).limit(5).all(),
        "chart": {"labels": labels, **chart},
    }
