"""A plan to reach a money goal by a date, for a person (Goals) or a business (Dashboard → Goal).

The idea, the way a careful adviser would put it:
1. How much has to be put aside each month from now to the date (and each week, which is easier to picture)?
2. How much is put aside now (the real pace: money in − money out, a month, over the last months)?
3. If that is not enough, where can it come from — first from what is wanted (eating out, entertainment …, at most
   half of each), then a little from what is needed but has room (food, fuel, phone …). What is essential (rent,
   health, school, taxes, salaries …) is never cut.
4. What still misses has to come from more income: a person's extra work, a business's extra sales or prices.
5. And the two honest alternatives: the date the cuts alone reach it, and the amount the date allows.

Amounts are plain numbers in one currency (a person's base currency, or a business's smallest unit)."""
from dataclasses import dataclass, field
from datetime import date, timedelta

DAYS_A_MONTH = 30.44
MIN_MONTHS, MAX_YEARS = 1, 30            # a goal is between a month and 30 years away


@dataclass
class Line:
    """One kind of spending a month, and how much of it could go: kind = "want" | "trim" | "need"."""
    name: str
    monthly: float
    kind: str = "need"
    max_cut: float = 0.0                 # 0.5 = at most half
    cut: float = 0.0                     # what the plan suggests cutting a month

    @property
    def keep(self):
        return self.monthly - self.cut


@dataclass
class Plan:
    remaining: float
    deadline: date
    months_left: float
    needed: float                        # to put aside a month, from now
    pace: float                          # put aside a month now
    income: float                        # money in a month now
    gap: float                           # needed − pace (≤ 0: on track)
    status: str                          # reached | on_track | cuts | income
    cuts: list = field(default_factory=list)          # the Lines the plan cuts (largest first)
    cut_total: float = 0.0
    extra_income: float = 0.0            # still missing a month after every cut
    eta: date | None = None              # at today's pace
    eta_with_cuts: date | None = None    # with every cut the plan can make
    reachable_by_deadline: float = 0.0   # what the date allows, with every cut
    lines: list = field(default_factory=list)          # all spending, needs first

    @property
    def weekly(self):
        return self.needed * 7 / DAYS_A_MONTH

    @property
    def share_of_income(self):
        """What the goal asks of each month's income (0.25 = a quarter), or None without income."""
        return self.needed / self.income if self.income > 0 else None


def months_between(today, deadline):
    return max((deadline - today).days, 0) / DAYS_A_MONTH


def deadline_error(today, deadline):
    """Why a deadline can't be used, or None."""
    if deadline is None:
        return "Choose the date you want to reach it by."
    if (deadline - today).days < MIN_MONTHS * 28:
        return "Choose a date at least a month away."
    if deadline > date(today.year + MAX_YEARS, today.month, min(today.day, 28)):
        return f"Choose a date within {MAX_YEARS} years."
    return None


def _after(today, remaining, per_month):
    if remaining <= 0:
        return today
    if per_month <= 0:
        return None
    try:
        return today + timedelta(days=remaining / per_month * DAYS_A_MONTH)
    except OverflowError:
        return None


def make(today, deadline, target, progress, income, lines):
    """The plan: target and progress in the same money; income = money in a month; lines = [Line] of spending a
    month. Pace = income − spending."""
    remaining = max(target - progress, 0)
    spending = sum(max(x.monthly, 0) for x in lines)
    pace = income - spending
    months = max(months_between(today, deadline), 1 / DAYS_A_MONTH)
    needed = remaining / months
    ordered = sorted(lines, key=lambda x: ({"want": 0, "trim": 1}.get(x.kind, 2), -x.monthly))
    plan = Plan(remaining=remaining, deadline=deadline, months_left=months, needed=needed, pace=pace, income=income,
                gap=needed - pace, status="on_track", lines=sorted(lines, key=lambda x: -x.monthly))
    plan.eta = _after(today, remaining, pace)
    possible = sum(x.monthly * x.max_cut for x in ordered if x.monthly > 0)
    plan.eta_with_cuts = _after(today, remaining, pace + possible)
    plan.reachable_by_deadline = progress + max(pace + possible, 0) * months
    if remaining <= 0:
        plan.status, plan.gap = "reached", 0
        return plan
    if plan.gap <= 0:
        return plan
    left = plan.gap
    for x in ordered:                    # wants first, the biggest first; then the trims; never the needs
        if left <= 0 or x.monthly <= 0 or x.max_cut <= 0:
            continue
        x.cut = min(x.monthly * x.max_cut, left)
        left -= x.cut
        plan.cuts.append(x)
    plan.cut_total = plan.gap - max(left, 0)
    plan.extra_income = max(left, 0)
    plan.status = "cuts" if plan.extra_income <= 0.5 else "income"
    return plan
