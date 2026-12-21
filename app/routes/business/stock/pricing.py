"""A suggested selling price (Stock → Price, and new products):

    suggested price = cost × (1 + transport %) × (1 + expenses % + keep %)

expenses % = the last 3 months' running costs and salaries ÷ the cost of goods sold (or bought, before any sale).
Rounded up to a tidy price (46,013 → 46,050)."""
from datetime import timedelta

from app.models import StockMovement
from app.models.business.stock import DEFAULT_MARKUP_PERCENT
from app.routes.business.finance.profit import profit_summary
from app.utils.money import decimals, round_to_whole_units
from app.utils.tenant import for_business
from app.utils.timezones import business_today

WINDOW_DAYS = 90
DEFAULT_KEEP = 10          # suggested "keep %" the first time, when expenses come from real numbers


def expenses_percent(business_id, today=None):
    """What running costs add to each item, from the last 3 months; None when there is nothing to go on."""
    today = today or business_today()
    start, end = today - timedelta(days=WINDOW_DAYS), today + timedelta(days=1)
    s = profit_summary(business_id, start, end)
    # running costs already hold equipment as depreciation (a share a month), not its whole price
    expenses = s["running_total"] + s["salaries"]
    base = s["cogs"]
    if not base:                                   # nothing sold yet: compare with what was bought
        base = sum(c or 0 for (c,) in for_business(StockMovement, business_id)
                   .filter(StockMovement.kind.in_(("purchase", "opening")), StockMovement.occurred_on >= start, StockMovement.occurred_on < end)
                   .with_entities(StockMovement.total_cost))
    if not base:
        return None
    return round(expenses * 100 / base, 1)


def tidy(minor, currency):
    """Round a price up to a tidy number: RWF 46,013 → 46,050 · USD 12.43 → 12.50."""
    if minor <= 0:
        return 0
    if decimals(currency):
        step = 50 if minor >= 10_000 else 10 if minor >= 1_000 else 1          # cents: 0.50 / 0.10 / 0.01
    else:
        step = 50 if minor >= 1_000 else 10 if minor >= 100 else 1
    return -(-int(minor) // step) * step                # up to the next step, in whole numbers


def suggest(cost, currency, transport=0, expenses=0, keep=0):
    """The suggested price for an item that costs `cost` (smallest unit)."""
    raw = cost * (1 + (transport or 0) / 100) * (1 + ((expenses or 0) + (keep or 0)) / 100)
    return tidy(round_to_whole_units(raw), currency)


def settings(business):
    """The percentages to start from: what was used last time, expenses from the real numbers."""
    expenses = expenses_percent(business.id)
    keep = business.price_keep_pct
    if keep is None:                     # never set: together they make the usual 25% (or 10% on top of expenses)
        keep = DEFAULT_KEEP if expenses is not None else DEFAULT_MARKUP_PERCENT
    return {"transport": business.price_transport_pct or 0, "expenses": expenses, "keep": keep,
            "expenses_known": expenses is not None}


def with_vat(price, rate_bp, currency):
    """A price with the VAT of its tax type inside (VAT-registered businesses: taxes are inside prices)."""
    if not rate_bp:
        return price
    return tidy(round_to_whole_units(price * (10000 + rate_bp) / 10000), currency)


def new_product_price(business, cost, rate_bp=None):
    """The first selling price of a product bought for the first time; with `rate_bp` (its tax type's VAT, when the
    business is VAT-registered) that VAT goes inside the price."""
    if business.price_keep_pct is None and not business.price_transport_pct:
        price = (cost * (100 + DEFAULT_MARKUP_PERCENT) * 2 + 100) // 200     # nothing chosen yet: cost + 25% (halves up)
    else:
        s = settings(business)
        price = suggest(cost, business.currency, s["transport"], s["expenses"] or 0, s["keep"])
    return with_vat(price, rate_bp, business.currency)
