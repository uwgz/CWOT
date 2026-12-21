"""Business amounts, stored as whole numbers of the currency's smallest unit:

    RWF, UGX, BIF, JPY, XOF, XAF  no cents     46,000 RWF  → 46000
    USD, EUR, KES, GBP …           2 decimals   12.50 USD   → 1250

Sums stay whole numbers; only parse (typing) and fmt / short (showing) convert. In templates:
    {{ sale.total|amount }} '1,250.50'   {{ d.sales|short_amount }} '2.81M'   {{ p.unit_cost|major }} 12.5
    {{ cur_step }} '0.01' or '1'
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Currencies without a minor unit (ISO 4217 exponent 0). Every other business currency has 2 decimals.
NO_CENTS = frozenset({"RWF", "UGX", "BIF", "JPY", "XOF", "XAF", "KRW", "VND", "CLP", "PYG", "GNF", "KMF", "DJF"})
MAX_MAJOR = Decimal("1000000000000")       # 1 trillion: anything bigger is a typo


class AmountError(ValueError):
    pass


def decimals(currency):
    return 0 if (currency or "RWF").upper() in NO_CENTS else 2


def _factor(currency):
    return 10 ** decimals(currency)


def current_currency():
    """The signed-in business's currency (RWF outside a business request: platform, landing page, commands)."""
    try:
        from flask import has_request_context
        from flask_login import current_user

        if has_request_context() and current_user and current_user.is_authenticated \
                and getattr(current_user, "kind", "") == "business":
            return current_user.business.currency
    except Exception:            # noqa: BLE001 — no app or no user: the default
        pass
    return "RWF"


def parse(text, currency):
    """'1,250.5' -> 125050 (USD) | '46,000' -> 46000 (RWF). Raises AmountError with a message for people."""
    raw = str(text if text is not None else "").replace(",", "").replace(" ", "").replace(" ", "").strip()
    if raw == "":
        raise AmountError("Enter an amount")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise AmountError("Enter a number, e.g. " + ("46000" if not decimals(currency) else "12.50"))
    if not value.is_finite() or abs(value) >= MAX_MAJOR:
        raise AmountError("That amount is too big")
    places = decimals(currency)
    if value != value.quantize(Decimal(1).scaleb(-places)):
        raise AmountError(f"{currency} amounts have no decimals" if not places else f"Use at most {places} decimals")
    return int((value * _factor(currency)).to_integral_value(ROUND_HALF_UP))


def to_major(minor, currency):
    """125050 -> Decimal('1250.50') (USD); 46000 -> Decimal('46000') (RWF)."""
    places = decimals(currency)
    return (Decimal(int(minor or 0)) / _factor(currency)).quantize(Decimal(1).scaleb(-places))


def major_number(minor, currency):
    """A plain number for JavaScript and charts: 125050 -> 1250.5 (USD)."""
    value = to_major(minor, currency)
    return int(value) if not decimals(currency) else float(value)


def plain(minor, currency):
    """What an amount box shows when editing: '1250.50' / '46000' (no thousands separators)."""
    if minor is None or minor == "":
        return ""
    return str(to_major(minor, currency))


def fmt(minor, currency, code=False):
    """125050 -> '1,250.50' (USD), 46000 -> '46,000' (RWF). code=True adds the currency: '1,250.50 USD'."""
    places = decimals(currency)
    value = to_major(minor, currency)
    text = f"{value:,.{places}f}"
    return f"{text} {currency}" if code else text


def price(minor, currency, code=False):
    """A price as people write it: '10' for 10.00, '7.50' for 7.50 (whole amounts without the .00)."""
    whole = int(minor or 0) % _factor(currency) == 0
    text = f"{to_major(minor, currency):,.0f}" if whole else fmt(minor, currency)
    return f"{text} {currency}" if code else text


def short(minor, currency):
    """2810000 → '2.81M', 85000 → '85K', small amounts in full; 999,600 → '1M'. Half up, exact decimals."""
    value = to_major(minor, currency)
    sign, v = ("−" if value < 0 else ""), abs(value)

    def cut(n, places):
        text = f"{n.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"
        return text.rstrip("0").rstrip(".") if "." in text else text

    if v >= 999_500:
        if v >= 999_995_000:
            return f"{sign}{cut(v / 1_000_000_000, 2)}B"
        return f"{sign}{cut(v / 1_000_000, 2)}M"
    if v >= 10_000:
        return f"{sign}{cut(v / 1000, 0)}K"
    return fmt(minor, currency)


# ---------------------------------------------------------------- rounding: one rule for the whole app
# every division of money rounds half up, in whole smallest units, with integer arithmetic

def divide_rounding_half_up(total, count):
    """total ÷ count in whole smallest units, halves up (away from zero for a loss): 35,800 ÷ 192 = 186; 0 when there
    is nothing to divide by.
    (Averages, cost of one item, a fee per month.)"""
    if not count:
        return 0
    total, count = int(total), int(count)
    sign = -1 if (total < 0) != (count < 0) else 1     # halves away from zero, like round_to_whole_units: −2.5 → −3
    q, r = divmod(abs(total), abs(count))
    return sign * (q + (1 if 2 * r >= abs(count) else 0))


def share_of_total(total, part, whole):
    """total × part ÷ whole, halves up: what `part` of `whole` items is worth (2 of 3 items costing 1,000 → 667)."""
    return divide_rounding_half_up(int(total) * int(part), whole)


def next_slice_of_total(total, already_taken, taking_now, whole):
    """The worth of the next `taking_now` of `whole` items after `already_taken`, so slices add up exactly
    (1,000 for 3, one at a time → 333, 334, 333)."""
    return share_of_total(total, already_taken + taking_now, whole) - share_of_total(total, already_taken, whole)


def split_exactly(total, count):
    """total in `count` parts that add up to it exactly: split_exactly(1000, 3) → [333, 334, 333]. The parts are
    next_slice_of_total one at a time, so taking them in several goes (returns, payments) adds up the same way."""
    return [next_slice_of_total(total, i, 1, count) for i in range(count)] if count else []


def round_to_whole_units(number):
    """A computed number (a float: an average over months, a price with percentages) to whole smallest units,
    halves away from zero: 2.5 → 3, -2.5 → -3 (Python's round() would give 2: "banker's rounding")."""
    return int(Decimal(str(number)).to_integral_value(ROUND_HALF_UP))


def round_to_cents(number):
    """An amount kept with 2 decimals (CountWell Personal, rates): halves up on the decimal digits people see:
    2.675 → 2.68 (round(2.675, 2) gives 2.67, because 2.675 is really 2.67499… as a float)."""
    return float(Decimal(str(number)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def percentage_of(part, total, places=1):
    """part as a percentage of total, halves up: percentage_of(1, 3) → 33.3; None when total is 0."""
    if not total:
        return None
    return float((Decimal(part) * 100 / Decimal(total)).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


class Money:
    """An amount of one currency in whole smallest units.

        Money.from_text("12.50", "USD") * 3            # Money(3750, 'USD')
        Money(1250, "USD").divided_by(4)               # Money(313, 'USD'): halves up
        Money(1000, "RWF").split_exactly(3)            # [333, 334, 333]

    Mixing two currencies is refused."""

    __slots__ = ("minor", "currency")

    def __init__(self, minor, currency):
        object.__setattr__(self, "minor", int(minor or 0))
        object.__setattr__(self, "currency", (currency or "RWF").upper())

    def __setattr__(self, *_):
        raise AttributeError("Money doesn't change: make a new one")

    @classmethod
    def from_text(cls, text, currency):
        return cls(parse(text, currency), currency)

    def _same_currency_amount(self, other):
        if not isinstance(other, Money):
            raise TypeError("Money with Money only")
        if other.currency != self.currency:
            raise ValueError(f"{self.currency} and {other.currency} can't be added or compared")
        return other.minor

    def __add__(self, other):
        return Money(self.minor + self._same_currency_amount(other), self.currency)

    def __sub__(self, other):
        return Money(self.minor - self._same_currency_amount(other), self.currency)

    def __neg__(self):
        return Money(-self.minor, self.currency)

    def __mul__(self, count):
        if not isinstance(count, int):
            raise TypeError("Money × a whole number (use .share_of for parts)")
        return Money(self.minor * count, self.currency)

    __rmul__ = __mul__

    def __eq__(self, other):
        return isinstance(other, Money) and (self.minor, self.currency) == (other.minor, other.currency)

    def __lt__(self, other):
        return self.minor < self._same_currency_amount(other)

    def __le__(self, other):
        return self.minor <= self._same_currency_amount(other)

    def __hash__(self):
        return hash((self.minor, self.currency))

    def __bool__(self):
        return self.minor != 0

    def divided_by(self, count):
        return Money(divide_rounding_half_up(self.minor, count), self.currency)

    def share_of(self, part, whole):
        return Money(share_of_total(self.minor, part, whole), self.currency)

    def split_exactly(self, count):
        return [Money(part, self.currency) for part in split_exactly(self.minor, count)]

    @property
    def major(self):
        return to_major(self.minor, self.currency)

    def __str__(self):
        return fmt(self.minor, self.currency, code=True)

    def __repr__(self):
        return f"Money({self.minor}, {self.currency!r})"


def register(app):
    """Template filters for the signed-in business's currency."""
    app.jinja_env.filters["amount"] = lambda v, cur=None: fmt(v, cur or current_currency())
    app.jinja_env.filters["short_amount"] = lambda v, cur=None: short(v, cur or current_currency())
    app.jinja_env.filters["major"] = lambda v, cur=None: major_number(v, cur or current_currency())
    app.jinja_env.filters["plain_amount"] = lambda v, cur=None: plain(v, cur or current_currency())
    app.jinja_env.filters["price"] = lambda v, cur=None: price(v, cur or current_currency())
    # a CountWellOne price with its currency ('9.99 USD a month'), or `unset`
    app.jinja_env.filters["fee_text"] = lambda v, cur, per="", unset="Price not set": (
        price(v, cur, True) + per if cur and v else unset)

    @app.context_processor
    def amount_input():
        cur = current_currency()
        return {"cur_step": "1" if not decimals(cur) else "0." + "0" * (decimals(cur) - 1) + "1",
                "cur_decimals": decimals(cur)}
