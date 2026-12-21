"""A person's goal plan (app/utils/goal_plan.py): their last full months of income and spending, each spending category
as a want (up to half can go), a need with some room (a small trim) or an essential (never cut)."""
from datetime import date, timedelta

from sqlalchemy import case, func

from app.extensions import db
from app.models import PersonalAccount as Account, PersonalTransaction as Transaction
from app.models.personal.finance import FINANCIAL_CATEGORIES, OTHER_EXPENSE, TransactionType
from app.utils import goal_plan
from app.utils.currency import to_base
from app.utils.timezones import personal_today

MONTHS, MIN_DAYS = 3, 30                 # the last 3 full months (a new person: this month, at least 30 days)

E = FINANCIAL_CATEGORIES["expense"]
# category → (kind, the most of it a plan may cut)
KINDS = {
    E["food_dining"]: ("want", 0.5), E["entertainment"]: ("want", 0.5), E["subscriptions"]: ("want", 0.5),
    E["travel_lodging"]: ("want", 0.6), E["clothing"]: ("want", 0.4), E["personal_care_fitness"]: ("want", 0.3),
    E["donations"]: ("want", 0.2), E["business_supplies"]: ("want", 0.2), OTHER_EXPENSE: ("want", 0.3),
    E["groceries"]: ("trim", 0.1), E["transportation_fuel"]: ("trim", 0.15), E["public_transit"]: ("trim", 0.1),
    E["utilities_telecom"]: ("trim", 0.25), E["utilities_core"]: ("trim", 0.1), E["bank_fees"]: ("trim", 0.25),
    # essential: never cut
    E["rent_mortgage"]: ("need", 0), E["healthcare"]: ("need", 0), E["pharmacy"]: ("need", 0),
    E["education"]: ("need", 0), E["taxes_paid"]: ("need", 0), E["auto_insurance_repairs"]: ("need", 0),
    E["property_maintenance"]: ("need", 0),
}

# what to say for each kind, in a sentence (shown beside the cut)
WHY = {"want": "a want: you choose it", "trim": "a need with some room", "need": "essential: kept as it is"}

# ways to earn more, shown when cutting is not enough (the first ones fit what the person already earns from)
INCOME_IDEAS = [
    ("Salary", "Ask about overtime, a raise or a better-paid role: your salary is your largest lever."),
    ("Freelance & Contract Work", "Take one more client or contract a month with the skills you already sell."),
    ("Business Revenue", "Grow your business: one more product, service or customer group."),
    ("Rental Income", "Rent out what earns nothing today: a room, a parking space, equipment."),
    ("", "Sell things you no longer use: furniture, clothes, electronics."),
    ("", "Start a small side income from a skill: tutoring, repairs, design, cooking, driving."),
    ("", "Put savings where they earn interest instead of a current account."),
]


def _months_back(today, n):
    """The first days of the last n full months, oldest first (the running month left out)."""
    y, m, out = today.year, today.month, []
    for _ in range(n):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        out.append(date(y, m, 1))
    return out[::-1]


def monthly(user):
    income, spend, _ = monthly_with_span(user)
    return income, spend


def monthly_with_span(user):
    """(income a month, {expense category: spending a month}) in the base currency: the average of the last 3 full
    months, from the first month with any (a new person: this month so far, counted as at least 30 days). Whole
    months, so a salary paid once a month counts once a month. Transfers and loans are left out."""
    today = personal_today(user)
    first_seen = (db.session.query(func.min(Transaction.date))
                  .filter(Transaction.user_id == user.id, Transaction.transfer_id.is_(None),
                          Transaction.type != TransactionType.LOAN, Transaction.date <= today).scalar())
    if first_seen is None:
        return 0.0, {}, 0
    full = [m for m in _months_back(today, MONTHS) if m >= first_seen.replace(day=1)]
    if full:
        since, until, months = full[0], today.replace(day=1), len(full)
    else:                                    # nothing before this month: this month so far, at least 30 days
        since, until = today.replace(day=1), today + timedelta(days=1)
        months = max(MIN_DAYS, (today - max(since, first_seen)).days + 1) / goal_plan.DAYS_A_MONTH
    # money in and money out added up apart (two sums, not a GROUP BY on "amount > 0": PostgreSQL refuses that)
    rows = (db.session.query(Transaction.category, Account.currency,
                             func.sum(case((Transaction.amount > 0, Transaction.amount), else_=0)),
                             func.sum(case((Transaction.amount < 0, Transaction.amount), else_=0)))
            .join(Account, Account.id == Transaction.account_id)
            .filter(Transaction.user_id == user.id, Transaction.transfer_id.is_(None),
                    Transaction.type != TransactionType.LOAN, Transaction.date >= since, Transaction.date < until)
            .group_by(Transaction.category, Account.currency).all())
    income, spend = 0.0, {}
    for category, currency, money_in, money_out in rows:
        if money_in:
            income += to_base(money_in, currency) / months
        if money_out:
            name = category or OTHER_EXPENSE
            spend[name] = spend.get(name, 0) + to_base(-money_out, currency) / months
    return income, spend, len(full)          # (0: this month so far)


def make(user, summary, goal):
    """The plan for the person's active goal (summary: the dashboard's numbers), or None without a date."""
    if goal is None or goal.target_date is None:
        return None
    income, spend = monthly(user)
    lines = [goal_plan.Line(name, amount, *KINDS.get(name, ("want", 0.3))) for name, amount in spend.items() if amount > 0]
    plan = goal_plan.make(personal_today(user), goal.target_date, summary["goal"], summary["progress"], income, lines)
    earned = {name for name, v in summary.get("incats", {}).items() if v > 0}
    # ideas for what they already earn from first (a raise, one more client …), then the ones anyone can try
    plan.ideas = ([text for source, text in INCOME_IDEAS if source and source in earned]
                  + [text for source, text in INCOME_IDEAS if not source])[:4]
    return plan
