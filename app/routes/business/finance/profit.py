"""Profit. Cash counts stock the day it is paid; profit counts its cost when it sells (weighted average cost,
stock/costing.py). Orders count when made, paid or not; their payments are cash, not new income.

    Sales − cost of goods sold                 = gross profit
    + other income − running costs − salaries  = net profit

What each money entry is: finance/rules.py. Property counts through its monthly depreciation entries (finance/depreciation.py).
"""
from collections import defaultdict

from sqlalchemy import case, func

from app.models import Sale, SaleItem, StockMovement, Transaction
from app.routes.business.finance.depreciation import first_month, in_period, prepaid, spread_filter
from app.routes.business.finance.rules import classify
from app.utils.tenant import for_business


def _between(q, column, start, end):
    if start:
        q = q.filter(column >= start)
    if end:
        q = q.filter(column < end)
    return q


def _pct(part, whole):
    return (part * 100 / whole) if whole else None


def _summary(sales, cogs, rows, returned=0, paid_ahead=None):
    """rows = [(kind, category, source, amount)]; returned = what returned goods were sold for (lowers sales);
    paid_ahead = {category: this period's share of expenses paid ahead}."""
    other_income, running, salaries = defaultdict(int), defaultdict(int), 0
    for kind, category, source, amount in rows:
        where = classify(kind, category, source)
        if where == "other_income":
            other_income[category] += amount
        elif where == "running":
            running[category] += amount
        elif where == "salaries":
            salaries += amount
    for category, amount in (paid_ahead or {}).items():
        running[category] += amount
    sales -= returned
    gross = sales - cogs
    other_total, running_total = sum(other_income.values()), sum(running.values())
    net = gross + other_total - running_total - salaries
    return {
        "sales": sales, "returns": returned, "cogs": cogs, "gross": gross, "gross_margin": _pct(gross, sales),
        "other_income": sorted(other_income.items(), key=lambda r: -r[1]), "other_income_total": other_total,
        "running": sorted(running.items(), key=lambda r: -r[1]), "running_total": running_total,
        "salaries": salaries, "net": net, "net_margin": _pct(net, sales + other_total),
    }


# Cost of goods sold: items sold + stock an audit found missing − found extra − goods customers brought back
COGS_KINDS = ("sale", "audit", "sale_return")
COGS = case((StockMovement.quantity < 0, StockMovement.total_cost), else_=-StockMovement.total_cost)


def _returned(business_id, start=None, end=None, by_day=False):
    """What customers brought back was sold for (stock/returns.py), in [start, end): a total, or [(day, amount)]."""
    from app.models import StockReturn

    q = _between(for_business(StockReturn, business_id).filter(StockReturn.kind == "sale"),
                 StockReturn.occurred_on, start, end)
    if by_day:
        return [(d, int(a or 0)) for d, a in q.with_entities(StockReturn.occurred_on, func.sum(StockReturn.refund))
                .group_by(StockReturn.occurred_on)]
    return int(q.with_entities(func.coalesce(func.sum(StockReturn.refund), 0)).scalar() or 0)


def tax_inside(business_id, start=None, end=None):
    """The tax (VAT …) inside the sales of [start, end), after what customers brought back: money collected for the
    tax office, which the sales include (every price includes its tax, app/utils/taxes.py). 0 when not registered."""
    from app.models import ReturnLine, StockReturn
    from app.utils.money import share_of_total

    collected = _between(for_business(SaleItem, business_id).join(Sale), Sale.sold_on, start, end).with_entities(
        func.coalesce(func.sum(SaleItem.tax_amount), 0)).scalar()
    back = (_between(for_business(ReturnLine, business_id).join(StockReturn).join(SaleItem, ReturnLine.sale_item_id == SaleItem.id)
                     .filter(StockReturn.kind == "sale", SaleItem.tax_amount.isnot(None)), StockReturn.occurred_on, start, end)
            .with_entities(SaleItem.tax_amount, ReturnLine.quantity, SaleItem.quantity))
    return int(collected or 0) - sum(share_of_total(t or 0, q, n) for t, q, n in back if n)


def profit_summary(business_id, start=None, end=None):
    """Profit and loss for [start, end). None = no limit. The database adds up (a few rows come back, however many
    sales and entries there are)."""
    sales = _between(for_business(Sale, business_id), Sale.sold_on, start, end).with_entities(
        func.coalesce(func.sum(Sale.total), 0)).scalar()
    cogs = _between(for_business(StockMovement, business_id).filter(StockMovement.kind.in_(COGS_KINDS)),
                    StockMovement.occurred_on, start, end).with_entities(func.coalesce(func.sum(COGS), 0)).scalar()
    rows = (_between(for_business(Transaction, business_id).filter(~spread_filter()), Transaction.occurred_on, start, end)
            .with_entities(Transaction.kind, Transaction.category, Transaction.source, func.sum(Transaction.amount))
            .group_by(Transaction.kind, Transaction.category, Transaction.source))
    out = _summary(int(sales or 0), int(cogs or 0), [(k, c, src, int(a or 0)) for k, c, src, a in rows],
                   _returned(business_id, start, end),
                   prepaid(business_id, start, end))
    out["tax_inside"] = tax_inside(business_id, start, end)
    return out


def profit_series(business_id, ranges):
    """Profit and loss for several date ranges at once (the Dashboard's months): one query per kind of record, added
    up per day by the database, then shared out to the ranges. ranges = [(start, end_exclusive)]; returns summaries."""
    lo, hi = min(r[0] for r in ranges), max(r[1] for r in ranges)
    sales = (_between(for_business(Sale, business_id), Sale.sold_on, lo, hi)
             .with_entities(Sale.sold_on, func.sum(Sale.total)).group_by(Sale.sold_on).all())
    cogs = (_between(for_business(StockMovement, business_id).filter(StockMovement.kind.in_(COGS_KINDS)), StockMovement.occurred_on, lo, hi)
            .with_entities(StockMovement.occurred_on, func.sum(COGS)).group_by(StockMovement.occurred_on).all())
    rows = (_between(for_business(Transaction, business_id).filter(~spread_filter()), Transaction.occurred_on, lo, hi)
            .with_entities(Transaction.occurred_on, Transaction.kind, Transaction.category, Transaction.source,
                           func.sum(Transaction.amount))
            .group_by(Transaction.occurred_on, Transaction.kind, Transaction.category, Transaction.source).all())
    ahead = for_business(Transaction, business_id).filter(spread_filter(), Transaction.occurred_on < hi).all()
    returns = _returned(business_id, lo, hi, by_day=True)
    out = []
    for start, end in ranges:
        inside = lambda d: start <= d < end          # noqa: E731
        out.append(_summary(sum(int(t or 0) for d, t in sales if inside(d)),
                            sum(int(c or 0) for d, c in cogs if inside(d)),
                            [(k, c, src, int(a or 0)) for d, k, c, src, a in rows if inside(d)],
                            sum(a for d, a in returns if inside(d)),
                            _shares(ahead, start, end)))
    return out


def _shares(entries, start, end):
    """{category: share in [start, end)} of expenses paid ahead (the same as depreciation.prepaid, for loaded rows)."""
    out = {}
    for tx in entries:
        if tx.occurred_on >= end:
            continue
        share = in_period(tx.amount, tx.useful_months, first_month(tx), start, end)
        if share:
            out[tx.category] = out.get(tx.category, 0) + share
    return out


def profit_by_product(business_id, start=None, end=None, limit=8):
    """Products ranked by gross profit (sales minus their cost) in [start, end)."""
    revenue, qty, names = defaultdict(int), defaultdict(int), {}
    items = (_between(for_business(SaleItem, business_id).join(Sale), Sale.sold_on, start, end)
             .with_entities(SaleItem.product_id, SaleItem.product_name, SaleItem.quantity, SaleItem.line_total))
    for pid, name, q, total in items:
        revenue[pid] += total
        qty[pid] += q
        names[pid] = name
    cost = defaultdict(int)
    moves = (_between(for_business(StockMovement, business_id).filter(StockMovement.kind == "sale"),
                      StockMovement.occurred_on, start, end).with_entities(StockMovement.product_id, StockMovement.total_cost))
    for pid, c in moves:
        cost[pid] += c or 0
    from app.models import ReturnLine, StockReturn          # what customers brought back counts off its product
    back = (_between(for_business(ReturnLine, business_id).join(StockReturn).filter(StockReturn.kind == "sale"),
                     StockReturn.occurred_on, start, end)
            .with_entities(ReturnLine.product_id, ReturnLine.quantity, ReturnLine.unit_price, ReturnLine.cost))
    for pid, q, price_each, c in back:
        if pid in revenue:
            revenue[pid] -= q * price_each
            qty[pid] -= q
            cost[pid] -= c or 0
    rows = [{"product_id": pid, "name": names[pid], "quantity": qty[pid], "revenue": revenue[pid], "cost": cost[pid],
             "profit": revenue[pid] - cost[pid], "margin": _pct(revenue[pid] - cost[pid], revenue[pid])}
            for pid in revenue]
    rows.sort(key=lambda r: -r["profit"])
    return rows[:limit] if limit else rows
