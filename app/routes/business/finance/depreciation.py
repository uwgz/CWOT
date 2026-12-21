"""Property (equipment, rental property) is spread over its useful life, starting the month it is bought; an
expense paid ahead over the months it covers. Cash goes out the day it is paid; profit carries a share a month:

    depreciation a month = cost ÷ useful months    (whole units, adding up to the cost exactly)
    book value           = cost − depreciation so far

Depreciation is written in Finance: one entry (kind "deprec", DEP-…) per property per month, dated the month's last
day, once the month is over. post() writes what is due (when the property is saved, and every day for all); profit
and book values read those entries. An expense paid ahead is shared out as it is read (prepaid below): a period
covering part of a month gets that part of the month's share.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import and_, case, func

from app.extensions import db
from app.models import Transaction
from app.utils.tenant import for_business
from app.utils.timezones import business_today

DEFAULT_MONTHS = 36
SOURCE = "depreciation"                 # source_id: the property's own Finance entry
CATEGORY = "Depreciation of equipment"


def _month_start(d):
    return d.replace(day=1)


def _add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def monthly_shares(cost, months):
    """cost split over months in whole units, adding up to cost exactly: [share of month 0, month 1, …]."""
    return [cost * (k + 1) // months - cost * k // months for k in range(months)]


def in_period(cost, months, bought_on, start, end):
    """The depreciation of one item in [start, end). start/end None = no limit (end: up to this month)."""
    months = months or DEFAULT_MONTHS
    first = _month_start(bought_on)
    end = end or _add_months(business_today(), 1)
    total = 0
    for k, share in enumerate(monthly_shares(cost, months)):
        m_start = _add_months(first, k)
        if m_start >= end:
            break
        m_end = _add_months(first, k + 1)
        lo, hi = max(m_start, start) if start else m_start, min(m_end, end)
        if hi <= lo:
            continue
        days, in_month = (hi - lo).days, monthrange(m_start.year, m_start.month)[1]
        total += share if days >= in_month else share * days // in_month
    return total


# ---- Depreciation entries -------------------------------------------------------------------------------------

def post(tx, today=None):
    """Write the missing depreciation entries of one property for its months that are over. Returns how many."""
    today = today or business_today()
    months = tx.useful_months or DEFAULT_MONTHS
    first = _month_start(tx.occurred_on)
    have = {d for (d,) in for_business(Transaction, tx.business_id).filter_by(source=SOURCE, source_id=tx.id)
            .with_entities(Transaction.occurred_on)}
    added = 0
    for k, share in enumerate(monthly_shares(tx.amount, months)):
        last_day = _add_months(first, k + 1) - timedelta(days=1)
        if last_day >= today:
            break
        if share and last_day not in have:
            db.session.add(Transaction(business_id=tx.business_id, kind="deprec", category=CATEGORY, amount=share,
                                       description=f"{tx.description} · month {k + 1} of {months}",
                                       occurred_on=last_day, source=SOURCE, source_id=tx.id))
            added += 1
    return added


def unpost(tx):
    """Remove a property's depreciation entries (it was deleted, or changed: post() writes them again)."""
    for_business(Transaction, tx.business_id).filter_by(source=SOURCE, source_id=tx.id).delete(synchronize_session=False)


def repost(tx):
    unpost(tx)
    db.session.flush()
    post(tx)


def post_all(today=None):
    """Every business: the depreciation entries due by today. Once a day (subscriptions.daily_tidy)."""
    added = 0
    for tx in Transaction.query.filter(Transaction.kind == "property"):
        added += post(tx, today)
    return added


@dataclass
class Item:
    tx: Transaction
    months: int
    in_period: int          # depreciation entries in the period asked for
    to_date: int            # depreciation entries up to the end of the period
    book_value: int         # cost − to_date


def equipment(business_id, start=None, end=None):
    """Property bought before `end`, with its depreciation entries in [start, end) and up to `end`, and its book value."""
    q = for_business(Transaction, business_id).filter(Transaction.kind == "property")
    if end:
        q = q.filter(Transaction.occurred_on < end)
    written = for_business(Transaction, business_id).filter(Transaction.source == SOURCE)
    if end:
        written = written.filter(Transaction.occurred_on < end)
    sums = {tx_id: (int(period or 0), int(total or 0)) for tx_id, period, total in written
            .with_entities(Transaction.source_id,
                           func.sum(case((Transaction.occurred_on >= start, Transaction.amount), else_=0)) if start
                           else func.sum(Transaction.amount), func.sum(Transaction.amount))
            .group_by(Transaction.source_id)}
    items = []
    for tx in q.order_by(Transaction.occurred_on, Transaction.id):
        period, so_far = sums.get(tx.id, (0, 0))
        items.append(Item(tx, tx.useful_months or DEFAULT_MONTHS, period, so_far, tx.amount - so_far))
    return items


# ---- Expenses paid ahead for several months -------------------------------------------------------------------

def spread_filter():
    """Expenses paid ahead for several months (prepaid() counts them; the profit's other sums leave them out)."""
    return and_(Transaction.kind == "expense", func.coalesce(Transaction.useful_months, 1) > 1)


def first_month(tx):
    return _month_start(tx.covers_from or tx.occurred_on)


def prepaid(business_id, start=None, end=None):
    """{category: the share of expenses paid ahead that falls in [start, end)}."""
    q = for_business(Transaction, business_id).filter(spread_filter())
    if end:
        q = q.filter(Transaction.occurred_on < end)
    out = {}
    for tx in q:
        share = in_period(tx.amount, tx.useful_months, first_month(tx), start, end)
        if share:
            out[tx.category] = out.get(tx.category, 0) + share
    return out
