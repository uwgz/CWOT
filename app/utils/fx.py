"""Exchange rates for CountWell Personal.

    refresh()   daily (cron or `flask fx-refresh`): fetch one Canadian dollar's rates and save them (FxRate); a rate
                that moved more than MAX_MOVE in a day is ignored
    load()      at most every RELOAD_SECONDS: copy the saved rates into currency.RATES (config's until one is saved)

Only the currencies in config.CAD_TO_OTHERS are kept."""
import json
import time
import urllib.request

SOURCE = "https://open.er-api.com/v6/latest/CAD"
MAX_MOVE = 0.25              # more than 25% in a day: not believed
RELOAD_SECONDS = 300
_loaded_at = None            # (None: not read yet on this server — read at the first page, never skipped)
as_of = None                 # when the rates in use were fetched (None = config.py's)


def _fetch(timeout=5):
    req = urllib.request.Request(SOURCE, headers={"User-Agent": "CountWell One"})
    with urllib.request.urlopen(req, timeout=timeout) as res:           # noqa: S310 — a fixed https address
        data = json.loads(res.read().decode("utf-8"))
    if data.get("result") != "success" or data.get("base_code") != "CAD":
        raise ValueError("unexpected answer")
    return {k: float(v) for k, v in (data.get("rates") or {}).items() if isinstance(v, (int, float)) and v > 0}


def refresh(app, fetched=None):
    """Fetch and save today's rates. Returns how many were saved (0 when the source can't be reached)."""
    from app.extensions import db
    from app.models import FxRate
    from app.models.mixins import utcnow
    from app.utils import currency

    if app.config.get("TESTING") and fetched is None:
        return 0
    try:
        rates = fetched if fetched is not None else _fetch()
    except Exception:  # noqa: BLE001 — no internet or a broken answer: keep yesterday's rates
        app.logger.warning("Exchange rates could not be fetched", exc_info=True)
        return 0
    saved = {r.code: r for r in FxRate.query.all()}
    n, now = 0, utcnow()
    for code in currency.FALLBACK:
        new = 1.0 if code == "CAD" else rates.get(code)
        if not new:
            continue
        old = saved[code].per_cad if code in saved else currency.FALLBACK[code]
        if old and abs(new - old) / old > MAX_MOVE and code in saved:
            app.logger.warning("Exchange rate of %s not believed: %s → %s", code, old, new)
            continue
        row = saved.get(code) or FxRate(code=code, per_cad=new)
        row.per_cad, row.updated_at = new, now
        db.session.add(row)
        n += 1
    db.session.commit()
    load(force=True)
    return n


def load(force=False):
    """Use the saved rates (every RELOAD_SECONDS at most). Never fails a page: on any problem the rates stay."""
    global _loaded_at, as_of
    # (monotonic time can start small on a new server: the first read must not wait for it)
    if not force and _loaded_at is not None and time.monotonic() - _loaded_at < RELOAD_SECONDS:
        return
    _loaded_at = time.monotonic()
    from app.extensions import db
    from app.models import FxRate
    from app.utils import currency

    try:
        rows = FxRate.query.all()
    except Exception:  # noqa: BLE001 — the table doesn't exist yet
        db.session.rollback()
        return
    for r in rows:
        if r.code in currency.RATES and r.per_cad > 0:
            currency.RATES[r.code] = r.per_cad
    if rows:
        as_of = max(r.updated_at for r in rows)


def init_app(app):
    @app.before_request
    def _rates():
        if not app.config.get("TESTING"):
            load()


def used_by(user):
    """The rates this person's totals use, shown so nobody trusts a number they can't see.
    {"base", "rows": [{"code", "in_base", "per_base"}], "as_of", "updated"}"""
    from app.extensions import db
    from app.models import PersonalAccount, PersonalLoan, PersonalProperty
    from app.utils import currency

    load()
    base = currency.base_of(user)
    used = set()
    for model in (PersonalAccount, PersonalProperty, PersonalLoan):
        used |= {c for (c,) in db.session.query(model.currency).filter(model.user_id == user.id).distinct() if c}
    rows = []
    for code in sorted(used - {base}):
        if code in currency.RATES and base in currency.RATES:
            in_base = currency.RATES[base] / currency.RATES[code]          # 1 code = in_base base
            # one line, the way people say it: 1 of the stronger currency = so many of the other (1 CAD = 1,066.39 RWF)
            if in_base >= 1:
                one, many, value = code, base, in_base
            else:
                one, many, value = base, code, (1 / in_base if in_base else 0)
            rows.append({"code": code, "in_base": in_base, "per_base": 1 / in_base if in_base else 0,
                         "one": one, "many": many, "value": value})
    return {"base": base, "rows": rows, "as_of": as_of, "updated": as_of is not None}


def report_link(user, info):
    """The Contact page, with a message about these rates ready to send, when one looks wrong (our email address is
    never shown: the message is sent from the Contact page)."""
    from flask import url_for

    lines = [f"1 {r['code']} = {r['in_base']:.6g} {info['base']}" for r in info["rows"]]
    when = info["as_of"].strftime("%d %b %Y %H:%M UTC") if info["as_of"] else "built-in rates"
    body = ("Suspicious exchange rate in CountWell Personal\n\nThis exchange rate looks wrong to me:\n\n" + "\n".join(lines)
            + f"\n\n(rates of {when})\n\nWhat I expected:\n")
    return url_for("site.contact", about="help", text=body)
