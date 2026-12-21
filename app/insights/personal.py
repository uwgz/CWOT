"""AI suggests for CountWell Personal: what to do to reach a goal (or to be on solid ground). analyse() takes plain
numbers (app/insights/gather.py) and returns facts {name: Fact} and actions [Action], most useful first. The AI
only words the actions; app/insights/wording.py checks and fills them. Base currency; a month = 30.44 days."""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.insights import stats

DAYS_A_MONTH = 30.44
PACE_DAYS = 90            # the saving pace: the same 90 days as the dashboard and the Goal page
MIN_PACE_DAYS = 30        # …and never less than 30 days, even for a new user
WINDOW_DAYS = 180         # spending habits (categories, essentials, savings rate): up to six months
BOOTSTRAP_DRAWS = 2000
EMERGENCY_TARGET = 3      # months of essential spending kept in cash (the usual advice is 3 to 6)
SAVINGS_RATE_TARGET = 20  # % of income kept (the "20" of the 50/30/20 rule)
SOONER_SHARE = 0.25       # with no target date, plans aim to reach the goal 25% sooner

# Expense categories (their labels, as saved) that are hard to cut quickly: rent, bills, food at home, health …
ESSENTIAL = {"Groceries", "Rent & Mortgage", "Utilities (Water, Electricity, Gas)", "Internet & Phone Services",
             "Transportation & Fuel", "Public Transit & Rideshare", "Healthcare & Medical Insurance",
             "Pharmacies & Medications", "Education & Tuition", "Property Operations & Maintenance",
             "Automobile Insurance & Repairs", "Taxes Paid"}
# The most a plan may ask to cut from a flexible category; categories not listed are never offered as cuts.
CUT_LIMITS = {"Food & Dining": 0.40, "Entertainment & Leisure": 0.40, "Streaming Services & Subscriptions": 0.50,
              "Apparel & Clothing": 0.35, "Travel & Lodging": 0.40, "Personal Care & Fitness": 0.20,
              "Administrative Fees & Bank Charges": 0.50, "Other Expense": 0.15}
MIN_CUT_SHARE = 0.02      # a category under 2% of spending isn't worth a suggestion
FREQ_PER_MONTH = {"weekly": 52 / 12, "biweekly": 26 / 12, "monthly": 1, "yearly": 1 / 12}


@dataclass
class Txn:
    day: date
    amount: float                 # base currency, signed: income > 0, expense < 0
    category: str = ""
    recurring: str = ""           # "" or weekly / biweekly / monthly / yearly (on the newest copy of a series)


@dataclass
class Loan:
    ref: str                      # who (shown on the page only; the AI never sees it)
    borrowed: bool
    left: float                   # still to pay, interest included, base currency
    rate: float                   # % for the whole loan
    start: date
    due: date


@dataclass
class Goal:
    amount: float
    progress: float
    cash_only: bool = False
    target: date = None


@dataclass
class PersonalData:
    today: date
    base: str
    txns: list                    # income and expenses of the last 12 months (no transfers, no loan cash)
    liquid: float = 0.0           # chequing + savings + cash
    credit_owed: float = 0.0      # credit card balances owed
    loans: list = field(default_factory=list)
    goal: Goal = None


@dataclass
class Fact:
    value: object
    kind: str                     # money · pct · months · date · days · count · name · text
    about: str                    # what it is, in a few words (told to the AI, never shown)
    private: bool = False         # a name: the AI is told only that it is a name


@dataclass
class Action:
    id: str
    kind: str
    level: str                    # urgent · goal · tip · info
    score: float                  # higher first, within a level
    facts: list                   # names of the facts it may quote
    how: list                     # how it was worked out: [(formula, what it means)]


LEVELS = ("urgent", "goal", "tip", "info")
# Within a level, which kind comes first (then the bigger score): safety before savings before habits
KIND_ORDER = ["stop_overspending", "pay_credit", "loan_overdue", "build_cushion", "goal_reached", "goal_eta",
              "goal_on_track", "goal_plan", "goal_cut", "goal_stalled", "collect_lent", "loan_order", "savings_rate",
              "trim_category", "review_recurring", "spending_rising", "oneoffs", "keep_recording", "set_goal",
              # business (app/insights/business.py)
              "salaries_unpaid", "losing_money", "losing_money_margin", "below_cost", "too_early", "restock", "raise_price", "discounts", "dead_stock",
              "overstock", "payroll", "waste", "costs_rising", "top_cost", "returns_b", "breakeven_b", "keep_recording_b"]
MIN_SOONER_MONTHS = 0.5   # a cut that brings the goal less than half a month sooner isn't worth a card


class Report:
    def __init__(self):
        self.facts, self.actions = {}, []
        self.level = "none"       # how much history: none · starting (< 30 days) · short (< 90) · full
        self.restock = []         # business: [(ref, name, lead days)] of the products to reorder (lead time form)

    def fact(self, name, value, kind, about, private=False):
        self.facts[name] = Fact(value, kind, about, private)
        return value

    def act(self, kind, level, score, facts, how, id=None):
        self.actions.append(Action(id or kind, kind, level, score, [f for f in facts if f in self.facts], how))

    def ordered(self):
        rank = {k: i for i, k in enumerate(KIND_ORDER)}
        return sorted(self.actions, key=lambda a: (LEVELS.index(a.level), rank.get(a.kind, len(rank)), -a.score))


def _seed(data):
    """The same history gives the same range: the seed comes from the data, not the clock."""
    return hash((data.today.toordinal(), len(data.txns), round(sum(t.amount for t in data.txns), 2))) & 0xFFFFFFFF


def analyse(data):
    r = Report()
    today = data.today
    txns = [t for t in data.txns if t.day <= today]
    first = min((t.day for t in txns), default=None)
    data_days = (today - first).days + 1 if first else 0
    r.fact("data_days", data_days, "days", "days of history the suggestions are based on")
    r.level = "none" if not first else ("starting" if data_days < 30 else ("short" if data_days < 90 else "full"))

    # ---- saving pace: the dashboard's number, with a range -------------------------------------------------------
    cut = today - timedelta(days=PACE_DAYS - 1)
    in_pace = [t for t in txns if t.day >= cut]
    pace_first = min((t.day for t in in_pace), default=None)
    measured = (today - pace_first).days + 1 if pace_first else PACE_DAYS
    # never less than a month: one good day (a salary) is not that much again every day of the month
    pace_days = min(PACE_DAYS, max(MIN_PACE_DAYS, measured))
    net = sum(t.amount for t in in_pace)
    pace = net / pace_days * DAYS_A_MONTH
    r.fact("pace_days", pace_days, "days", "days the saving pace is measured over")
    r.fact("pace", pace, "money", "net saved per month at the current pace (income minus expenses)")
    daily = [0.0] * pace_days
    start = today - timedelta(days=pace_days - 1)
    for t in in_pace:
        daily[(t.day - start).days] += t.amount
    draws = stats.block_bootstrap(daily, 7, BOOTSTRAP_DRAWS, _seed(data)) if in_pace else []
    pace_low, pace_high = (stats.percentile(draws, 10), stats.percentile(draws, 90)) if draws else (pace, pace)
    r.fact("pace_low", pace_low, "money", "a cautious monthly pace (1 chance in 10 of being lower)")
    r.fact("pace_high", pace_high, "money", "a hopeful monthly pace (1 chance in 10 of being higher)")
    r.fact("pace_positive_pct", (sum(1 for p in draws if p > 0) / len(draws) * 100) if draws else 0, "pct",
           "how often re-drawn weeks of history end up saving")

    # ---- spending habits over up to six months -------------------------------------------------------------------
    w_cut = today - timedelta(days=WINDOW_DAYS - 1)
    in_window = [t for t in txns if t.day >= w_cut]
    w_first = min((t.day for t in in_window), default=today)
    window_days = min(WINDOW_DAYS, (today - w_first).days + 1)
    per_month = DAYS_A_MONTH / window_days
    r.fact("window_days", window_days, "days", "days the spending habits are measured over")
    income = sum(t.amount for t in in_window if t.amount > 0) * per_month
    spend = -sum(t.amount for t in in_window if t.amount < 0) * per_month
    by_cat = {}
    for t in in_window:
        if t.amount < 0:
            c = t.category or "Other Expense"
            by_cat[c] = by_cat.get(c, 0) - t.amount * per_month
    essential = sum(v for c, v in by_cat.items() if c in ESSENTIAL)
    r.fact("income_month", income, "money", "income per month")
    r.fact("spend_month", spend, "money", "spending per month")
    r.fact("essential_month", essential, "money", "essential spending per month (housing, bills, groceries, health, transport)")

    cuts = []  # (category, its monthly amount, the share a plan may cut, what that saves a month)
    for c, v in sorted(by_cat.items(), key=lambda kv: -kv[1]):
        limit = CUT_LIMITS.get(c)
        if limit and spend and v / spend >= MIN_CUT_SHARE:
            cuts.append((c, v, limit, v * limit))
    flexible = sum(v for _, v, _, _ in cuts)
    most_saved = sum(s for *_, s in cuts)

    # ---- not enough history yet ----------------------------------------------------------------------------------
    if r.level in ("none", "starting"):
        r.act("keep_recording", "info", 0, ["data_days"],
              [("30 days", "from 30 days of history the suggestions use your own spending; from 90 days, trends")])
        if r.level == "none":
            return r

    # ---- spending more than earning ------------------------------------------------------------------------------
    if pace < 0:
        r.fact("overspend", -pace, "money", "how much more is spent than earned each month")
        facts = ["overspend", "pace_days"]
        how = [("pace = (income − expenses of the last {pace_days} days) ÷ {pace_days} × 30.44",
                "the same pace as on your dashboard")]
        if flexible:
            share = min(1.0, -pace / flexible)
            r.fact("breakeven_cut_pct", share * 100, "pct", "the cut across flexible spending that stops the overspending")
            r.fact("flexible_month", flexible, "money", "flexible spending per month (eating out, leisure, subscriptions, clothing …)")
            facts += ["breakeven_cut_pct", "flexible_month"]
            how.append(("cut = overspend ÷ flexible spending", "the same share taken from each flexible category"))
        r.act("stop_overspending", "urgent", -pace, facts, how)

    # ---- credit cards and loans ----------------------------------------------------------------------------------
    if data.credit_owed > 0:
        r.fact("credit_owed", data.credit_owed, "money", "owed on credit cards")
        r.act("pay_credit", "urgent", data.credit_owed, ["credit_owed"],
              [("pay first", "card interest is usually far higher than anything savings earn")])

    borrowed = [l for l in data.loans if l.borrowed and l.left > 0]
    if borrowed:
        ranked = sorted(borrowed, key=lambda l: (l.due >= today, -stats.per_year(l.rate, l.start, l.due), l.left))
        top = ranked[0]
        r.fact("loan_first", top.ref, "name", "the loan to repay first", private=True)
        r.fact("loan_first_left", top.left, "money", "still to repay on that loan, interest included")
        r.fact("loan_first_rate", stats.per_year(top.rate, top.start, top.due), "pct", "that loan's rate per year")
        r.fact("loans_borrowed_left", sum(l.left for l in borrowed), "money", "still to repay on all borrowed loans")
        r.fact("loans_borrowed_count", len(borrowed), "count", "borrowed loans not yet repaid")
        overdue = top.due < today
        r.act("loan_overdue" if overdue else "loan_order", "urgent" if overdue else "tip", top.left,
              ["loan_first", "loan_first_left", "loan_first_rate", "loans_borrowed_left", "loans_borrowed_count"],
              [("overdue loans first, then the highest yearly rate", "each extra payment saves the most interest"),
               ("yearly rate = (1 + rate for the whole loan) ^ (365 ÷ days of the loan) − 1",
                "so loans of different lengths can be compared")])

    lent_late = [l for l in data.loans if not l.borrowed and l.left > 0 and l.due < today]
    if lent_late:
        r.fact("lent_late_total", sum(l.left for l in lent_late), "money", "money lent that is past its due date")
        r.fact("lent_late_count", len(lent_late), "count", "loans given that are past their due date")
        r.act("collect_lent", "tip", sum(l.left for l in lent_late), ["lent_late_total", "lent_late_count"],
              [("due date passed", "asking now keeps the money counting towards your goal")])

    # ---- emergency fund ------------------------------------------------------------------------------------------
    base_spend = essential or spend
    if base_spend > 0:
        months_covered = max(data.liquid, 0) / base_spend
        r.fact("cushion_months", months_covered, "months", "months of essential spending the cash accounts cover")
        if months_covered < EMERGENCY_TARGET:
            target = EMERGENCY_TARGET * base_spend
            r.fact("cushion_target", target, "money", f"{EMERGENCY_TARGET} months of essential spending")
            r.fact("cushion_gap", target - max(data.liquid, 0), "money", "still to put aside for that")
            facts = ["cushion_months", "cushion_target", "cushion_gap"]
            how = [("cushion = cash in chequing, savings and cash ÷ essential spending a month", ""),
                   (f"target = {EMERGENCY_TARGET} × essential spending a month", "the usual advice is 3 to 6 months")]
            if pace > 0:
                r.fact("cushion_eta_months", (target - max(data.liquid, 0)) / pace, "months",
                       "months to get there at the current pace")
                facts.append("cushion_eta_months")
            r.act("build_cushion", "urgent" if months_covered < 1 else "tip", EMERGENCY_TARGET - months_covered,
                  facts, how)

    # ---- the goal ------------------------------------------------------------------------------------------------
    g = data.goal
    if g and g.amount > 0:
        remaining = g.amount - g.progress
        r.fact("goal", g.amount, "money", "the savings goal")
        r.fact("goal_left", max(remaining, 0), "money", "what is left to reach the goal")
        if remaining <= 0:
            r.act("goal_reached", "goal", 0, ["goal"], [])
        else:
            _goal(r, g, remaining, pace, pace_low, pace_high, cuts, most_saved, flexible, today)

    # ---- no goal: savings rate -----------------------------------------------------------------------------------
    elif income > 0:
        rate = (income - spend) / income * 100
        r.fact("savings_rate", rate, "pct", "share of income kept")
        if rate < SAVINGS_RATE_TARGET:
            extra = SAVINGS_RATE_TARGET / 100 * income - (income - spend)
            r.fact("savings_rate_target", SAVINGS_RATE_TARGET, "pct", "the usual target share of income kept")
            r.fact("savings_rate_extra", extra, "money", "more to keep each month to reach that share")
            r.act("savings_rate", "tip", extra, ["savings_rate", "savings_rate_target", "savings_rate_extra"],
                  [("savings rate = (income − spending) ÷ income", f"{SAVINGS_RATE_TARGET}% is the usual target")])
        r.act("set_goal", "info", 0, [], [])

    # ---- cuts with no goal: the biggest ones, with what they save in a year -------------------------------------
    if not (g and g.amount > 0) and cuts and pace >= 0:
        for i, (c, v, limit, saved) in enumerate(cuts[:2], 1):
            r.fact(f"cut{i}_category", c, "text", "a spending category")
            r.fact(f"cut{i}_month", v, "money", "spent on it per month")
            r.fact(f"cut{i}_pct", limit * 100, "pct", "the cut suggested")
            r.fact(f"cut{i}_saves", saved, "money", "saved per month")
            r.fact(f"cut{i}_year", saved * 12, "money", "saved in a year")
            r.act("trim_category", "tip", saved,
                  [f"cut{i}_category", f"cut{i}_month", f"cut{i}_pct", f"cut{i}_saves", f"cut{i}_year"],
                  [("saves = monthly spending × cut", "")], id=f"trim{i}")

    # ---- repeating costs -----------------------------------------------------------------------------------------
    recurring = sum(-t.amount * FREQ_PER_MONTH.get(t.recurring, 0) for t in txns if t.recurring and t.amount < 0)
    if recurring and income > 0 and recurring / income >= 0.5:
        r.fact("recurring_month", recurring, "money", "repeating expenses per month")
        r.fact("recurring_share", recurring / income * 100, "pct", "share of income already spoken for by repeating expenses")
        r.act("review_recurring", "tip", recurring, ["recurring_month", "recurring_share"],
              [("weekly × 52 ÷ 12, every two weeks × 26 ÷ 12, yearly ÷ 12", "every repeating expense as a monthly amount")])

    # ---- spending trend (3 full months or more) ------------------------------------------------------------------
    unusual = {id(t) for t in _unusual(txns)}               # one-offs don't make a trend
    months = _full_months([t for t in txns if id(t) not in unusual], today)
    if len(months) >= 3:
        spends = [m for _, m in months]
        slope, _ = stats.theil_sen(spends)
        typical = stats.median(spends)
        if typical > 0 and slope / typical >= 0.03:
            r.fact("spend_rise", slope, "money", "how much spending grows each month")
            r.fact("spend_rise_pct", slope / typical * 100, "pct", "that growth as a share of a typical month")
            r.fact("trend_months", len(spends), "count", "full months looked at")
            r.act("spending_rising", "tip", slope, ["spend_rise", "spend_rise_pct", "trend_months"],
                  [("Theil–Sen slope", "the middle value of the slopes between every pair of months: one odd month "
                                       "can't tip it")])

    # ---- one-off expenses in the pace ----------------------------------------------------------------------------
    outs = _unusual(in_pace)
    if outs and measured >= MIN_PACE_DAYS:
        total = sum(-t.amount for t in outs)
        r.fact("oneoff_count", len(outs), "count", "unusually large expenses in the pace")
        r.fact("oneoff_total", total, "money", "their total")
        r.fact("pace_without", (net + total) / pace_days * DAYS_A_MONTH, "money", "the monthly pace without them")
        r.act("oneoffs", "info", total, ["oneoff_count", "oneoff_total", "pace_without"],
              [("modified z-score above 3.5", "compared with the other expenses of the same category, using medians")])
    return r


def _goal(r, g, remaining, pace, pace_low, pace_high, cuts, most_saved, flexible, today):
    """The goal actions: when, the range, what to change to get there sooner (or at all)."""
    how_eta = [("months = what is left ÷ pace", ""),
               ("range: weeks of your own history re-drawn 2,000 times", "the low and high are the 10th and 90th percentiles")]
    if pace > 0:
        months = remaining / pace
        r.fact("eta", stats.add_months(today, months), "date", "when the goal is reached at the current pace")
        r.fact("eta_months", months, "months", "months to the goal at the current pace")
        facts = ["goal_left", "pace", "eta", "eta_months"]
        if pace_low > 0:
            r.fact("eta_late", stats.add_months(today, remaining / pace_low), "date", "a cautious date")
            facts.append("eta_late")
        if pace_high > 0:
            r.fact("eta_early", stats.add_months(today, remaining / pace_high), "date", "a hopeful date")
            facts.append("eta_early")
        r.act("goal_eta", "goal", 1e9, facts, how_eta)

    # the target: the person's date, or 25% sooner
    if g.target and g.target > today:
        target_months = max(stats.months_between(today, g.target), 0.5)
        r.fact("target", g.target, "date", "the date the person wants to reach the goal by")
    elif pace > 0:
        target_months = remaining / pace * (1 - SOONER_SHARE)
    else:
        target_months = None

    if target_months:
        needed = remaining / target_months
        r.fact("needed_pace", needed, "money", "monthly saving needed to reach the goal by the target")
        r.fact("target_months", target_months, "months", "months to the target")
        gap = needed - pace
        how = [("needed = what is left ÷ months to the target", ""), ("gap = needed − current pace", "")]
        if gap <= 0:
            r.fact("ahead_by", -gap, "money", "saved each month beyond what the target needs")
            r.act("goal_on_track", "goal", 1e8, ["needed_pace", "pace", "ahead_by", "target"], how)
        else:
            r.fact("pace_gap", gap, "money", "more to save each month to meet the target")
            facts = ["needed_pace", "pace", "pace_gap", "target", "target_months"]
            if flexible and gap <= most_saved:
                share = gap / flexible
                r.fact("plan_cut_pct", share * 100, "pct", "the same cut across flexible spending that closes the gap")
                r.fact("flexible_month", flexible, "money", "flexible spending per month")
                facts += ["plan_cut_pct", "flexible_month"]
                how.append(("cut = gap ÷ flexible spending", "the same share from each flexible category"))
            else:
                extra = gap - most_saved
                r.fact("plan_extra_income", extra, "money", "income still needed each month after the realistic cuts")
                r.fact("plan_max_cuts", most_saved, "money", "what realistic cuts save a month at most")
                facts += ["plan_extra_income", "plan_max_cuts"]
                how.append(("extra income = gap − the most realistic cuts save", ""))
            r.act("goal_plan", "goal", 1e8, facts, how)

    # one category at a time: what it changes
    for i, (c, v, limit, saved) in enumerate(cuts[:3], 1):
        new_pace = pace + saved
        if new_pace <= 0:
            continue
        new_months = remaining / new_pace
        if pace > 0 and remaining / pace - new_months < MIN_SOONER_MONTHS:
            continue
        r.fact(f"cut{i}_category", c, "text", "a spending category")
        r.fact(f"cut{i}_month", v, "money", "spent on it per month")
        r.fact(f"cut{i}_pct", limit * 100, "pct", "the cut suggested")
        r.fact(f"cut{i}_saves", saved, "money", "saved per month")
        r.fact(f"cut{i}_eta", stats.add_months(today, new_months), "date", "when the goal would be reached")
        facts = [f"cut{i}_category", f"cut{i}_month", f"cut{i}_pct", f"cut{i}_saves", f"cut{i}_eta"]
        score = saved
        if pace > 0:
            sooner = remaining / pace - new_months
            if sooner < MIN_SOONER_MONTHS:
                continue
            r.fact(f"cut{i}_sooner", sooner, "months", "months sooner than now")
            facts.append(f"cut{i}_sooner")
            score = sooner
        r.act("goal_cut", "goal", score, facts,
              [("new pace = pace + monthly spending × cut", ""), ("months = what is left ÷ new pace", "")],
              id=f"cut{i}")

    if pace <= 0 and not cuts:
        r.act("goal_stalled", "goal", 0, ["goal_left", "pace"], how_eta[:1])


def _full_months(txns, today):
    """[(YYYY-MM, spending)] of the full calendar months from the first one with activity (the running month left out)."""
    if not txns:
        return []
    by = {}
    for t in txns:
        if t.amount < 0:
            k = (t.day.year, t.day.month)
            by[k] = by.get(k, 0) - t.amount
    first = min(t.day for t in txns)
    y, m = first.year, first.month
    if first.day > 1:                         # a month that started part-way is not a full month
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    out = []
    while (y, m) < (today.year, today.month):
        out.append((f"{y}-{m:02d}", by.get((y, m), 0.0)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _unusual(txns):
    """Expenses far above the others of their category (modified z-score > 3.5, categories with 5 expenses or more)."""
    by = {}
    for t in txns:
        if t.amount < 0:
            by.setdefault(t.category or "", []).append(t)
    out = []
    for items in by.values():
        if len(items) < 5:
            continue
        values = [-t.amount for t in items]
        out += [t for t in items if stats.mad_z(-t.amount, values) > 3.5]
    return out
