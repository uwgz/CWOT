"""Transaction rules: the ledger, transfers between accounts, repeating transactions and the red / blue flags.
Other pages (dashboard, journal, notifications) read the ledger through these functions."""
import calendar
from datetime import date, timedelta

from flask import abort
from sqlalchemy import func

from app.extensions import db
from app.models import PersonalAccount as Account, PersonalLoan as Loan, PersonalSetting as Setting
from app.models import PersonalTransaction as Transaction
from app.models.personal.finance import FINANCIAL_CATEGORIES, RecurringFrequency, TransactionType
from app.models.personal.user import FLAG_DEFAULTS
from app.routes.personal.notifications import services as notify
from app.utils.currency import base_of, convert, money, to_base
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)
from app.utils.timezones import personal_today

# What the Add transaction pop-up may create. Loan cash is only ever created on the Loans page.
MANUAL_KINDS = ("expense", "income", "transfer")
EDIT_WINDOW_DAYS = 7

TX_MESSAGE = "Transaction not saved. Check the accounts, amount and date."
MISSING_FIELDS_MESSAGE = "Transaction not saved. A category and a description are required."
CATEGORY_MESSAGE = "Transaction not saved. Choose a category from the list."
LOAN_LOCKED_MESSAGE = "Cash that belongs to a loan is managed on the Loans page."
RECORDED_WITH_MESSAGE = ("This was recorded together with {business}. Use Undo: once {business} agrees, it is removed "
                         "from both sides.")
OWNER_LOCKED_MESSAGE = ("{business} is your stake in a business: money goes in as a transfer the business confirms, "
                        "and comes out when the business sends it. It can't be changed here.")


def _stakes(user):
    """{account id: link} for the accounts that are the person's stake in a linked business."""
    from app.utils import owners

    return {l.account_id: l for l in owners.links_of_person(user) if l.is_active and l.account_id}


def _owner_locked(user, t):
    """The business's name when this transaction (or the other side of its transfer) is on a linked stake account."""
    stakes = _stakes(user)
    if not stakes:
        return None
    accounts = {t.account_id}
    if t.transfer_id:
        accounts |= {x.account_id for x in Transaction.query.filter_by(user_id=user.id, transfer_id=t.transfer_id)}
    link = next((stakes[a] for a in accounts if a in stakes), None)
    return link.business.name if link else None

def _not_recorded_with_business(user, t):
    """Money recorded with a linked business (even into an ordinary account, like a share of profit) is only
    removed by Undo, agreed by both sides."""
    hit = owner_rows(user, [{"id": t.id}])
    if hit:
        name = hit[t.id].business.name
        raise TransactionError(RECORDED_WITH_MESSAGE.format(business=name))


def owner_rows(user, rows):
    """{transaction id: OwnerTransfer} for the rows shown that a business transfer recorded. They are changed only
    together with the business: Undo (agreed by both sides), never edit or delete."""
    from app.models import OwnerTransfer

    ids = {r["id"] for r in rows}
    if not ids:
        return {}
    done = OwnerTransfer.query.filter_by(person_id=user.id, status="done").all()
    if not done:
        return {}
    by_transfer = {t.person_transfer_id: t for t in done if t.person_transfer_id}
    out = {}
    for t in done:
        for tid in (t.person_transfer_id, t.person_fee_tx_id):
            if tid in ids:
                out[tid] = t
    if by_transfer:
        q = Transaction.query.filter(Transaction.user_id == user.id, Transaction.id.in_(ids),
                                     Transaction.transfer_id.in_(list(by_transfer)))
        for x in q:
            out[x.id] = by_transfer[x.transfer_id]
    return out


# ---- red / blue flags: the cost of living never gets a red flag ----
ESSENTIAL_EXPENSES = {FINANCIAL_CATEGORIES["expense"][k] for k in (
    "groceries", "rent_mortgage", "utilities_core", "utilities_telecom", "transportation_fuel",
    "public_transit", "healthcare", "pharmacy", "education", "property_maintenance",
    "auto_insurance_repairs", "bank_fees", "taxes_paid")}
# Income that builds wealth on its own gets a blue flag at a lower bar than a normal pay cheque.
WEALTH_INCOME = {FINANCIAL_CATEGORIES["income"][k] for k in ("investments", "dividends", "rental_income", "interest")}
FLAG_DAYS = 90          # only recent transactions are judged (same window the saving pace uses)
BLUE_BAR_FACTOR = 2     # blue bar for income is this many times the red bar (half of it for wealth income)
FLAG_MIN_SAMPLE = 3     # ...once there are at least this many other transactions of that kind to compare with

# Allowed range of each setting as stored (shares are fractions; the form shows them as percent)
FLAG_LIMITS = dict(mean_factor=(1.5, 10), month_share=(0.10, 1.0), pace_share=(0.10, 1.0), gap_share=(0.005, 0.10))
# name, label, unit shown in the form, step, hint
FLAG_FIELDS = [
    ("mean_factor", "Unusual size", "×", 0.5,
     f"Flag an income or expense this many times bigger than your usual one (average of the last {FLAG_DAYS} days)."),
    ("month_share", "Share of a month", "%", 5,
     "Flag any single income or expense worth at least this share of your average month."),
    ("pace_share", "Goal: saving pace", "%", 5,
     "With a goal: flag a non-essential expense worth this share of a month of your saving pace."),
    ("gap_share", "Goal: what is left", "%", 0.5,
     "With a goal: or this share of what is still missing to reach it, whichever is smaller."),
]


class TransactionError(ValueError):
    pass


def _category_ok(kind, category):
    return category in FINANCIAL_CATEGORIES.get(kind, {}).values()


def _accounts(user):
    return {a.id: a for a in Account.query.filter_by(user_id=user.id)}


# ---- reading ------------------------------------------------------------------------------------

def all_tx(user, limit=None):
    """Newest first. A transfer is listed once, from its outgoing leg.
    Each row also carries the balance of its account right after that transaction."""
    # running balance per account, worked out before LIMIT (the opening balance is added in Python)
    running = func.sum(Transaction.amount).over(
        partition_by=Transaction.account_id,
        order_by=(Transaction.date.asc(), Transaction.id.asc())).label("running")

    q = (db.session.query(Transaction, Account.name, Account.currency, running, Loan.person, Account.opening)
         .join(Account, Account.id == Transaction.account_id)
         .outerjoin(Loan, Loan.id == Transaction.loan_id)
         .filter(Transaction.user_id == user.id)
         .order_by(Transaction.date.desc(), Transaction.id.desc()))
    if limit:
        q = q.limit(limit * 2)  # a transfer is two rows, so read enough to still fill the list
    rows = [dict(id=t.id, user_id=t.user_id, account_id=t.account_id, date=t.date.isoformat(),
                 amount=t.amount, type=t.type.value, category=t.category, note=t.note,
                 transfer_id=t.transfer_id, loan_id=t.loan_id, loan=person, account=name, currency=cur,
                 balance=round_to_cents(bal), scheduled=t.date > personal_today(user),
                 recurring=t.is_recurring, recur_freq=t.recur_freq.value if t.recur_freq else None)
            for t, name, cur, bal, person in ((t, n, c, (op or 0) + (r or 0), p) for t, n, c, r, p, op in q)]
    legs = {r["transfer_id"]: r for r in rows if r["transfer_id"] and r["amount"] > 0}
    # a transfer at the edge of the LIMIT window can lose its incoming leg: fetch those legs directly
    lost = {r["transfer_id"] for r in rows if r["transfer_id"] and r["amount"] < 0 and r["transfer_id"] not in legs}
    if lost:
        extra = (db.session.query(Transaction, Account.name, Account.currency)
                 .join(Account, Account.id == Transaction.account_id)
                 .filter(Transaction.user_id == user.id, Transaction.transfer_id.in_(lost), Transaction.amount > 0))
        for t, name, cur in extra:
            legs[t.transfer_id] = dict(id=t.id, account_id=t.account_id, date=t.date.isoformat(), amount=t.amount,
                                       type=t.type.value, category=t.category, note=t.note,
                                       transfer_id=t.transfer_id, account=name, currency=cur)
    out = []
    for r in rows:
        if r["transfer_id"]:
            if r["amount"] > 0:
                continue  # show a transfer once, from its outgoing leg
            r["to"] = legs.get(r["transfer_id"])
        out.append(r)
    return out[:limit] if limit else out


def tx_totals(user):
    """Income, expenses and transfers over the whole ledger (a transfer is counted once), in the base currency."""
    inc = exp = xfer = 0.0
    for cur, transfer, money_in, total, _ in _sums(user, Transaction.type != TransactionType.LOAN,
                                                   Transaction.date <= personal_today(user)):   # (scheduled: once due)
        v = to_base(abs(total), cur)
        if transfer:
            if not money_in:                 # a transfer counted once, by the money that left
                xfer += v
        elif money_in:
            inc += v
        else:
            exp += v
    return inc, exp, xfer


def _sums(user, *where):
    """[(currency, is a transfer, money in, total, count)]: the ledger added up in the database, one line per
    currency and kind, so each currency is converted once (never row by row)."""
    transfer = Transaction.transfer_id.isnot(None)
    money_in = Transaction.amount > 0
    return (db.session.query(Account.currency, transfer, money_in, func.sum(Transaction.amount), func.count())
            .join(Account, Account.id == Transaction.account_id)
            .filter(Transaction.user_id == user.id, *where)
            .group_by(Account.currency, transfer, money_in).all())


def edit_cutoff():
    """Transactions on or after this date (ISO) can still be edited."""
    return (personal_today() - timedelta(days=EDIT_WINDOW_DAYS)).isoformat()


# ---- add, edit, delete --------------------------------------------------------------------------

def add_transaction(user, *, kind, account_id, to_account_id, amount, received, on, category, note):
    """Record income, an expense or a transfer. Returns the message to show. Commits."""
    accs = _accounts(user)
    src, dst = accs.get(account_id), accs.get(to_account_id) if kind == "transfer" else None
    if kind not in MANUAL_KINDS or not amount or src is None or (kind == "transfer" and (dst is None or dst is src)):
        raise TransactionError(TX_MESSAGE)
    amount, received = abs(amount), abs(received or 0)
    if not note or not category:
        raise TransactionError(MISSING_FIELDS_MESSAGE)
    if not _category_ok(kind, category):
        raise TransactionError(CATEGORY_MESSAGE)

    stakes = _stakes(user)
    if src.id in stakes:                     # money out of a stake is sent by the business, not typed here
        raise TransactionError(OWNER_LOCKED_MESSAGE.format(business=stakes[src.id].business.name))
    if kind == "transfer" and dst.id in stakes:
        # a transfer to a business you own: sent to the business, recorded once it confirms what arrived
        from app.utils import owners

        link = stakes[dst.id]
        expected = amount if src.currency == dst.currency else (received or round_to_cents(convert(amount, src.currency, dst.currency)))
        try:
            owners.send_in(link, user, account=src, amount=amount, expected=expected, note=note)
        except owners.OwnerError as e:
            raise TransactionError(str(e)) from e
        return (f"Sent to {link.business.name}. It is recorded here once {link.business.name} confirms it arrived; "
                "you will be told.")

    if kind == "transfer":
        if src.currency == dst.currency:
            received = amount  # same currency: what leaves is what arrives
        else:
            received = received or round_to_cents(convert(amount, src.currency, dst.currency))
        if received <= 0:
            raise TransactionError(TX_MESSAGE)
        out = Transaction(user_id=user.id, account_id=src.id, date=on, amount=-amount,
                          type=TransactionType.TRANSFER, category=category, note=note)
        db.session.add(out)
        db.session.flush()
        out.transfer_id = out.id
        db.session.add(Transaction(user_id=user.id, account_id=dst.id, date=on, amount=received,
                                   type=TransactionType.TRANSFER, category=category, note=note, transfer_id=out.id))
        message = "Transfer saved."
    else:
        db.session.add(Transaction(user_id=user.id, account_id=src.id, date=on,
                                   amount=amount if kind == "income" else -amount,
                                   type=TransactionType(kind), category=category, note=note))
        message = "Transaction added."
    db.session.commit()
    return message


def edit_transaction(user, tid, *, account_id, to_account_id, amount, received, on, category, note):
    """Change a transaction (or both sides of a transfer). Only the last EDIT_WINDOW_DAYS days. Commits."""
    t = Transaction.query.filter_by(id=tid, user_id=user.id).first()
    if not t:
        raise TransactionError("Transaction not found.")
    if t.date.isoformat() < edit_cutoff():
        abort(403)
    if t.type == TransactionType.LOAN:
        raise TransactionError(LOAN_LOCKED_MESSAGE)
    _not_recorded_with_business(user, t)
    locked = _owner_locked(user, t)
    stakes = _stakes(user)
    if locked or to_account_id in stakes or account_id in stakes:
        raise TransactionError(OWNER_LOCKED_MESSAGE.format(business=locked or "This account"))
    accs = _accounts(user)
    src = accs.get(account_id)
    if not amount or src is None:
        raise TransactionError(TX_MESSAGE)
    amount, received = abs(amount), abs(received or 0)
    if not note or not category:
        raise TransactionError(MISSING_FIELDS_MESSAGE)
    kind = "transfer" if t.transfer_id else ("income" if t.amount > 0 else "expense")
    if not _category_ok(kind, category):
        raise TransactionError(CATEGORY_MESSAGE)

    if t.transfer_id:
        legs = Transaction.query.filter_by(user_id=user.id, transfer_id=t.transfer_id).all()
        out = next((x for x in legs if x.amount < 0), None)
        inn = next((x for x in legs if x.amount > 0), None)
        dst = accs.get(to_account_id)
        if out is None or dst is None or dst.id == src.id:
            raise TransactionError(TX_MESSAGE)
        # keep the amount that arrived unless the amount or an account changed
        same = inn is not None and amount == abs(out.amount) and src.id == out.account_id and dst.id == inn.account_id
        if src.currency == dst.currency:
            arrived = amount
        elif received:
            arrived = received      # the amount the person typed
        elif same:
            arrived = inn.amount
        else:
            arrived = round_to_cents(convert(amount, src.currency, dst.currency))
        if arrived <= 0:
            raise TransactionError(TX_MESSAGE)
        out.account_id, out.date, out.amount, out.category, out.note = src.id, on, -amount, category, note
        if inn is None:
            inn = Transaction(user_id=user.id, type=TransactionType.TRANSFER, transfer_id=out.transfer_id)
            db.session.add(inn)
        inn.account_id, inn.date, inn.amount, inn.category, inn.note = dst.id, on, arrived, category, note
        message = "Transfer updated."
    else:
        old = db.session.get(Account, t.account_id)
        if old is not None and old.currency != src.currency:
            raise TransactionError("A transaction cannot move to an account in another currency. Delete it and add it again.")
        t.account_id, t.date, t.category, t.note = src.id, on, category, note
        t.amount = amount if t.amount > 0 else -amount  # money in stays in, money out stays out
        message = "Transaction updated."
    db.session.commit()
    return message


def delete_transaction(user, tid):
    """Cash that belongs to a live loan is only removed from the Loans page. Commits."""
    t = Transaction.query.filter_by(id=tid, user_id=user.id).first()
    if not t:
        raise TransactionError("Transaction not found.")
    if t.type == TransactionType.LOAN and t.loan_id is not None:
        raise TransactionError(LOAN_LOCKED_MESSAGE)
    _not_recorded_with_business(user, t)
    locked = _owner_locked(user, t)
    if locked:
        raise TransactionError(OWNER_LOCKED_MESSAGE.format(business=locked))
    if t.transfer_id:  # remove both legs
        Transaction.query.filter_by(user_id=user.id, transfer_id=t.transfer_id).delete()
    else:
        db.session.delete(t)
    db.session.commit()


# ---- repeating transactions ---------------------------------------------------------------------

def series_day(t):
    """The day of the month a repeating transaction started on (its first copy): 31 for a salary first paid on
    31 January, even when the latest copy fell on 28 February."""
    first = (Transaction.query.filter(Transaction.user_id == t.user_id, Transaction.account_id == t.account_id,
                                      Transaction.amount == t.amount, Transaction.type == t.type,
                                      Transaction.category == t.category, Transaction.note == t.note,
                                      Transaction.date <= t.date)
             .order_by(Transaction.date).first())
    return (first or t).date.day


def next_date(d, freq, day=None):
    """The date after d. Monthly / yearly keep the day of the month (`day`: the series' own day, series_day), clamped
    to the month's length: 31 Jan → 28 Feb → 31 Mar, never sliding to the 28th for good."""
    freq = RecurringFrequency(freq)
    if freq == RecurringFrequency.WEEKLY:
        return d + timedelta(days=7)
    if freq == RecurringFrequency.BIWEEKLY:
        return d + timedelta(days=14)
    months = 1 if freq == RecurringFrequency.MONTHLY else 12
    y, m0 = divmod(d.year * 12 + d.month - 1 + months, 12)
    m = m0 + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, min(day or d.day, last))


def make_recurring(user, tid, freq):
    t = Transaction.query.filter_by(id=tid, user_id=user.id).first()
    if not t:
        raise TransactionError("Transaction not found.")
    if t.transfer_id or t.type == TransactionType.LOAN:
        raise TransactionError("Only income and expenses can repeat.")
    if freq not in RecurringFrequency.values():
        raise TransactionError("Choose how often it repeats.")
    if t.is_recurring:
        raise TransactionError("This transaction already repeats.")
    t.is_recurring, t.recur_freq = True, RecurringFrequency(freq)
    db.session.commit()
    return f"Repeats {freq}. The next one is on {next_date(t.date, freq, series_day(t)).isoformat()}."


def end_recurring(user, tid):
    t = Transaction.query.filter_by(id=tid, user_id=user.id).first()
    if not t or not t.is_recurring:
        raise TransactionError("This transaction does not repeat.")
    t.is_recurring, t.recur_freq = False, None
    db.session.commit()


def _notify_recurring(user, tip, last, n):
    """One notification per repeating transaction, even when several missed periods were caught up at once."""
    kind = "income" if last.amount > 0 else "expense"
    amount = f"{abs(last.amount):,.2f} {tip.account.currency}"
    if n == 1:
        title, body = f"Recurring {kind} posted: {last.note}", f"{amount} on {last.date:%b %d, %Y}."
    else:
        title = f"Recurring {kind} posted {n} times: {last.note}"
        body = f"{amount} each, the latest on {last.date:%b %d, %Y}."
    notify.add(user, "recurring", title, body, endpoint="personal.transactions.index", commit=False)


def run_due_recurring(user):
    """Create every copy that has come due, catching up on missed periods. Call before reading the ledger."""
    today = personal_today(user)
    changed = False
    repeating = Transaction.query.filter_by(user_id=user.id, is_recurring=True)
    if not any(t.recur_freq and next_date(t.date, t.recur_freq, t.date.day) <= today for t in repeating):
        return                               # (the usual case: nothing due, nothing locked)
    # Something is due: lock those rows, so two pages opened at once can't post the same copy twice (the second
    # waits, then finds the flag already moved to the new copy). SQLite (tests) has no row locks.
    for cur in repeating.with_for_update().all():
        freq = cur.recur_freq
        if freq is None:
            continue
        first, made = cur, 0
        day = series_day(cur)
        nxt = next_date(cur.date, freq, day)
        while nxt <= today:
            new = Transaction(user_id=user.id, account_id=cur.account_id, date=nxt, amount=cur.amount,
                              type=cur.type, category=cur.category, note=cur.note, is_recurring=True, recur_freq=freq)
            db.session.add(new)
            cur.is_recurring, cur.recur_freq = False, None  # the flag moves to the newest copy
            cur, nxt, changed, made = new, next_date(nxt, freq, day), True, made + 1
        if made:
            _notify_recurring(user, first, cur, made)
    if changed:
        db.session.commit()


def recurring_calendar(user, months=24):
    """{iso date: [info, ...]} for every repeating transaction, from its latest copy up to `months` ahead.
    Uses the same stepping as run_due_recurring, so the dates match."""
    horizon = personal_today(user) + timedelta(days=31 * months)
    out = {}
    for t in Transaction.query.filter_by(user_id=user.id, is_recurring=True):
        if t.recur_freq is None:
            continue
        info = dict(type=t.type.value.title(), category=t.category or "Uncategorized",
                    kind="income" if t.amount > 0 else "expense",
                    amount=f"{abs(t.amount):,.2f} {t.account.currency}", freq=t.recur_freq.value)
        d, day = t.date, series_day(t)
        while d <= horizon:
            out.setdefault(d.isoformat(), []).append(info)
            d = next_date(d, t.recur_freq, day)
    return out


# ---- red / blue flags: settings -----------------------------------------------------------------

def _scale(name):
    return 1 if name == "mean_factor" else 100  # shares are shown as percent


def flag_prefs(user):
    """The person's flag settings, or the defaults when they have never saved any."""
    s = user.setting
    return {k: (getattr(s, "flag_" + k) if s else v) for k, v in FLAG_DEFAULTS.items()}


def flag_fields(user):
    """What the Settings form needs for each input: label, hint, unit, current value and limits."""
    prefs = flag_prefs(user)
    out = []
    for name, label, unit, step, hint in FLAG_FIELDS:
        k, (lo, hi) = _scale(name), FLAG_LIMITS[name]
        out.append(dict(name=name, label=label, unit=unit, step=step, hint=hint,
                        value=f"{prefs[name] * k:g}", min=f"{lo * k:g}", max=f"{hi * k:g}"))
    return out


def _save_flag_prefs(user, values):
    if user.setting is None:
        db.session.add(Setting(user_id=user.id, base_currency=base_of(user), **{"flag_" + k: v for k, v in values.items()}))
    else:
        for k, v in values.items():
            setattr(user.setting, "flag_" + k, v)
    db.session.commit()


def set_flag_prefs(user, values):
    """values: {name: number as shown in the form (percent for shares)}. Commits."""
    stored = {}
    for name, label, unit, step, hint in FLAG_FIELDS:
        k, (lo, hi) = _scale(name), FLAG_LIMITS[name]
        raw = values.get(name)
        if raw is None or not lo <= raw / k <= hi:
            raise TransactionError(f"{label} must be a number from {lo * k:g} to {hi * k:g}{unit}.")
        stored[name] = round(raw / k, 4)
    _save_flag_prefs(user, stored)


def reset_flag_prefs(user):
    _save_flag_prefs(user, FLAG_DEFAULTS)


# ---- red / blue flags: flagging the rows --------------------------------------------------------

def _window_stats(user, since):
    """[sum, count] of income and of expenses since a date, in the base currency.
    Transfers and loan cash are left out, like everywhere else."""
    inc, exp = [0.0, 0], [0.0, 0]
    for cur, _, money_in, total, n in _sums(user, Transaction.transfer_id.is_(None),
                                            Transaction.type != TransactionType.LOAN, Transaction.date >= since):
        t = inc if money_in else exp
        t[0] += to_base(abs(total), cur)
        t[1] += n
    return inc, exp


def flag_transactions(user, rows, s=None):
    """Add r["flag"] ("red", "blue" or None) and r["flag_note"]: an amount at least mean_factor times the average of
    its kind over FLAG_DAYS, or (with an active goal) one big enough to set the goal back or move it closer."""
    from app.routes.personal.dashboard.services import summary

    for r in rows:
        r["flag"], r["flag_note"] = None, ""

    cutoff = personal_today(user) - timedelta(days=FLAG_DAYS)
    (inc_sum, inc_n), (exp_sum, exp_n) = _window_stats(user, cutoff)
    p = flag_prefs(user)

    s = s or summary(user)
    gap = s["goal"] - s["progress"]
    use_goal = s["has_goal"] and gap > 0
    pace = s["monthly"]
    if use_goal:
        bars = [p["gap_share"] * gap]
        if pace > 0:
            bars.append(p["pace_share"] * pace)
        bar = min(bars)

    def days_of_progress(v):
        return f"about {v / pace * 30.44:.0f} days of your saving pace" if pace > 0 else \
               f"{v / gap * 100:.1f}% of what is left to your goal"

    for r in rows:
        if r.get("transfer_id") or r["type"] == "loan" or date.fromisoformat(r["date"]) < cutoff:
            continue
        v = to_base(abs(r["amount"]), r["currency"])
        cat = r["category"] or ""
        expense = r["amount"] < 0
        total, n = (exp_sum, exp_n) if expense else (inc_sum, inc_n)
        mean = (total - v) / (n - 1) if n - 1 >= FLAG_MIN_SAMPLE else 0   # average of the others
        notes = []

        if mean > 0 and v >= p["mean_factor"] * mean:
            kind = "expense" if expense else "income"
            notes.append(f"{v / mean:.1f}x your usual {kind} (average {money(mean)}).")
        else:
            month_avg = s["avg_expense"] if expense else s["avg_income"]
            if month_avg > 0 and v >= p["month_share"] * month_avg:
                kind = "expense" if expense else "income"
                notes.append(f"{v / month_avg * 100:.0f}% of your average monthly {kind}.")

        if use_goal:
            if expense and cat not in ESSENTIAL_EXPENSES and v >= bar:
                notes.append(f"Non-essential spend that sets your goal back {days_of_progress(v)}.")
            elif not expense and v >= bar * BLUE_BAR_FACTOR / (2 if cat in WEALTH_INCOME else 1):
                notes.append(f"Income that moves your goal closer by {days_of_progress(v)}.")

        if notes:
            r["flag"] = "red" if expense else "blue"
            r["flag_note"] = " ".join(notes)
    return rows
