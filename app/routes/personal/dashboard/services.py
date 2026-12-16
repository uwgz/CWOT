"""Dashboard numbers. They read the other pages' tables (accounts, properties, loans, goal, transactions);
nothing is stored here."""
from datetime import date, timedelta

from sqlalchemy import func

from app.extensions import db
from app.models import PersonalAccount as Account, PersonalLoan as Loan, PersonalProperty as Property
from app.models import PersonalTransaction as Transaction
from app.models.personal.finance import OTHER_EXPENSE, OTHER_INCOME, AccountType, LoanDirection, LoanStatus, TransactionType
from app.utils.currency import to_base


def summary(user):
    """Everything the dashboard (and the accounts, goal and transactions pages) show at the top, in the base
    currency: net worth and its parts, the goal and its progress, and the last six months of income and expenses."""
    from app.routes.personal.accounts.services import get_accounts
    from app.routes.personal.goals.services import active_goal

    # --- goal ---
    g = active_goal(user)
    goal = g.amount if g else 0
    cash_only = bool(g and g.cash_only)

    # --- accounts ---
    accts = get_accounts(user)
    acct_total = sum(a["base"] for a in accts)  # credit accounts are negative here
    liquid_types = {AccountType.CHEQUING.value, AccountType.SAVINGS.value, AccountType.CASH.value}
    liquid = sum(a["base"] for a in accts if a["type"] in liquid_types)
    owed = -sum(a["base"] for a in accts if a["type"] == AccountType.CREDIT.value)

    # --- properties ---
    prop_total = sum(to_base(v, cur) for cur, v in
                     db.session.query(Property.currency, func.sum(Property.current_value))
                     .filter(Property.user_id == user.id).group_by(Property.currency))

    # --- loans ---
    lent = borrowed = 0.0
    for loan in Loan.query.filter(Loan.user_id == user.id, Loan.status != LoanStatus.SETTLED):
        v = to_base(loan.outstanding, loan.currency)             # minus what was already repaid
        if loan.direction == LoanDirection.LENT:
            lent += v
        else:
            borrowed += v

    # --- totals ---
    total = acct_total + prop_total + lent - borrowed

    progress = (liquid - owed - borrowed) if cash_only else total

    by_cur = {}
    for a in accts:
        by_cur[a["currency"]] = by_cur.get(a["currency"], 0) + a["balance"]

    # --- last 6 months ---
    today = date.today()
    keys, y, m = [], today.year, today.month
    for _ in range(6):
        keys.append(f"{y}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    keys.reverse()

    inc, exp, cats, incats = {k: 0.0 for k in keys}, {k: 0.0 for k in keys}, {}, {}
    points = []  # every income/expense of the 6 months as (iso date, value in base currency), for the dashboard chart
    rows = (db.session.query(Transaction.date, Transaction.amount, Transaction.category, Account.currency)
            .join(Account, Account.id == Transaction.account_id)
            .filter(Transaction.user_id == user.id, Transaction.transfer_id.is_(None),
                    Transaction.type != TransactionType.LOAN,
                    Transaction.date >= date.fromisoformat(keys[0] + "-01"),
                    Transaction.date <= today).all())          # (scheduled ones count once their day has come)
    # the last 90 days, today included (the same as AI suggests' PACE_DAYS)
    net, first, cut = 0.0, None, today - timedelta(days=89)
    for r_date, amount, category, currency in rows:
        v = to_base(amount, currency)
        k = r_date.isoformat()[:7]
        points.append((r_date.isoformat(), v))
        if k in inc:
            if v > 0:
                inc[k] += v
                src = category or OTHER_INCOME
                incats[src] = incats.get(src, 0) + v
            else:
                exp[k] -= v
                c = category or OTHER_EXPENSE
                cats[c] = cats.get(c, 0) - v
        if r_date >= cut:
            net += v
            first = min(first, r_date) if first else r_date

    # average per month over full months, from the first month with activity (so new users are not diluted)
    start = next((i for i, k in enumerate(keys) if inc[k] or exp[k]), None)
    if start is None:
        avg_income = avg_expense = 0.0
    else:
        span = keys[start:]
        full = span[:-1] or span  # leave out the running month, unless it is the only one
        avg_income = sum(inc[k] for k in full) / len(full)
        avg_expense = sum(exp[k] for k in full) / len(full)

    # --- goal projection: the pace from the first transaction of the last 90 days to today ---
    pace_days = 90 if not first else min(90, (today - first).days + 1)
    monthly = net / pace_days * 30.44
    remaining = goal - progress
    eta, years = None, None
    if remaining > 0 and monthly > 0:
        years = remaining / monthly / 12
        try:
            eta = today + timedelta(days=remaining / monthly * 30.44)
        except OverflowError:
            pass

    return dict(
        accts=accts, total=total, acct_total=acct_total, liquid=liquid, owed=owed,
        prop_total=prop_total, lent=lent, borrowed=borrowed, by_cur=by_cur,
        goal=goal, has_goal=goal > 0, cash_only=cash_only, progress=progress,
        reached=goal > 0 and remaining <= 0,
        pct=max(0, min(100, progress / goal * 100)) if goal else 0,
        # shown as a whole number rounded down: 99.6% reads 99%, never 100% before the goal is really reached
        pct_text=(100 if goal > 0 and remaining <= 0 else int(max(0, min(100, progress / goal * 100)))) if goal else 0,
        monthly=monthly, pace_days=pace_days, eta=eta, years=years, months=keys, inc=inc, exp=exp,
        cats=cats, incats=incats, points=sorted(points),
        avg_income=avg_income, avg_expense=avg_expense,
    )
