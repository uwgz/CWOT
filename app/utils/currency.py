"""Several currencies for CountWell Personal: rates in config.py (CAD_TO_OTHERS, refreshed by app/utils/fx.py);
totals are shown in each person's base currency."""
import math

from flask import g, has_request_context
from flask_login import current_user
from markupsafe import Markup

import config

FALLBACK = dict(config.CAD_TO_OTHERS)          # the rates written in config.py
RATES = dict(FALLBACK)                         # the rates in use: today's, once app/utils/fx.py has saved them
BASE = config.PERSONAL_BASE_CURRENCY   # used until a person picks their own base currency

if BASE not in RATES:
    raise ValueError(f"PERSONAL_BASE_CURRENCY '{BASE}' must be one of the currencies in CAD_TO_OTHERS (config.py)")

MAX_AMOUNT = 1e12  # anything bigger is a typo and would break the sums


def base_of(user):
    """A user's base currency: the one saved in Settings, or the default when none is saved (or it is unknown)."""
    s = getattr(user, "setting", None)
    return s.base_currency if s and s.base_currency in RATES else BASE


def base_currency():
    """The base currency for the current request (the signed-in user's), looked up once per request."""
    if not has_request_context():
        return BASE
    if "base" not in g:
        g.base = base_of(current_user) if getattr(current_user, "kind", "") == "personal" else BASE
    return g.base


def rates_to_base(base=None):
    """How much of the base currency one unit of each currency is worth."""
    base = base or base_currency()
    return {cur: RATES[base] / r for cur, r in RATES.items()}


def to_base(v, cur):
    return v * RATES[base_currency()] / RATES[cur]


def convert(v, from_cur, to_cur):
    """An amount in one currency, expressed in another."""
    return v * RATES[to_cur] / RATES[from_cur]


def money(v, cur=None):
    from app.utils.money import decimals

    cur = cur or base_currency()
    d = decimals(cur)                      # RWF, JPY … have no cents (the same list as CountWell Business)
    sign = "-" if v < 0 else ""
    return f"{sign}{abs(v):,.{d}f} {cur}"


_UNITS = ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K"))


def short_number(v):
    """5000000 -> 5M, 5250 -> 5.25K, 999 stays 999."""
    a = round(abs(v))
    s = "-" if v < 0 and a else ""
    for i, (n, u) in enumerate(_UNITS):
        if a >= n:
            if i and round(a / n, 2) >= 1000:  # 999,999 reads as 1M, not 1000K
                n, u = _UNITS[i - 1]
            return s + f"{a / n:.2f}".rstrip("0").rstrip(".") + u
    return f"{s}{a}"

def compact(v, cur=None, exact=False):
    """Short amount with the currency. From 1,000 up it also gets an eye that shows the full number.
    Below 1,000 the number is rounded, unless exact=True (used in tables, where cents matter)."""
    cur = cur or base_currency()
    short = f"{short_number(v)} {cur}"
    if abs(v) < 999.5:
        return money(v, cur) if exact else short
    full = money(v, cur).replace(".00 ", " ")
    return Markup(
        '<span class="amt-wrap"><span class="amt" data-short="{0}" data-full="{1}">{0}</span>'
        '<button type="button" data-eye class="ml-2 align-middle text-sm font-normal text-slate-400 hover:text-slate-600" '
        'aria-label="Show full amount" title="Show full amount"><i class="fa-regular fa-eye"></i></button></span>'
    ).format(short, full)


def rate(v):
    """Show an exchange rate without a long tail of decimals: 1,066.39 · 1.3712 · 0.000937743."""
    if v >= 100:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return f"{v:.6g}"


def num(v):
    """Turn a form value into a finite float within bounds, or None if it is not usable."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and abs(x) <= MAX_AMOUNT else None


def register(app):
    """Template filters for the personal pages. "pmoney" because "money" is the business one (whole RWF)."""
    app.add_template_filter(money, "pmoney")
    app.add_template_filter(compact, "compact")
    app.add_template_filter(rate, "rate")
