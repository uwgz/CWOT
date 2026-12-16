"""AI suggests for CountWell Business: what to change for more profit. analyse() takes plain numbers
(app/insights/gather.py, with the Finance page's formulas) and returns facts and ranked actions; the AI only words
them. Amounts in normal units; a month = 30.44 days; the window is the last 90 days (or since the first record)."""
from dataclasses import dataclass, field, fields
from datetime import date, timedelta
from decimal import Decimal


def _plain(obj):
    """Every Decimal (PostgreSQL's sums) as a float: Decimal × float is a TypeError."""
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, Decimal):
            setattr(obj, f.name, float(v))
        elif isinstance(v, list) and v and isinstance(v[0], Decimal):
            setattr(obj, f.name, [float(x) for x in v])

from app.insights import stats
from app.insights.personal import Report

DAYS_A_MONTH = 30.44
WINDOW_DAYS = 90
SERVICE_LEVEL_Z = 1.65        # safety stock for about 95 days in 100 without running out
DEFAULT_LEAD_DAYS = 7         # when the supplier's delivery time isn't set
COVER_DAYS = 30               # a restock buys this many days of sales on top of the delivery time
DEAD_DAYS = 60                # no sale for this long: dead stock
OVERSTOCK_DAYS = 120          # more than this many days of sales in stock: cash tied up
TARGET_COVER_DAYS = 60        # what overstock is measured against
PRICE_STEP = 5                # a price test: + 5%
MIN_REVENUE_SHARE = 0.05      # products under 5% of sales are too small for a price suggestion
MIN_TRADING_DAYS = 30         # before 30 days of sales, nothing is turned into "a month": one good or bad day isn't a month
MIN_PRODUCT_DAYS = 30         # a product's pace needs 30 days in stock …
MIN_PRODUCT_SALES = 3         # … and 3 sales
RETURN_RATE = 5               # % of items brought back that is worth a look


@dataclass
class Product:
    ref: str                      # P1, P2 … (what the AI sees)
    name: str                     # shown on the page only
    sku: str = ""                 # for the delivery-time form
    quantity: int = 0
    min_level: int = 0
    unit_cost: float = 0.0        # average cost of one in stock
    price: float = 0.0            # selling price now
    stock_value: float = 0.0
    lead_days: int = None         # supplier's delivery time (Stock: set on the AI suggests page); None: not set
    sold: int = 0                 # in the window, after returns
    revenue: float = 0.0
    cost: float = 0.0             # cost of what was sold
    discount: float = 0.0         # list price − price actually charged, in the window
    returned: int = 0
    daily: list = field(default_factory=list)     # units sold each day of the window, oldest first
    last_sale: date = None
    since: date = None            # the first day it came into stock (its first purchase or opening stock)

    def __post_init__(self):
        _plain(self)


@dataclass
class Pnl:
    sales: float = 0.0
    cogs: float = 0.0
    other_income: float = 0.0
    running: float = 0.0
    salaries: float = 0.0

    def __post_init__(self):
        _plain(self)

    @property
    def gross(self):
        return self.sales - self.cogs

    @property
    def net(self):
        return self.gross + self.other_income - self.running - self.salaries


@dataclass
class BusinessData:
    today: date
    currency: str
    first_day: date               # first day anything was recorded (None: nothing yet)
    window: Pnl                   # from the first sale (at most the last WINDOW_DAYS days): the days the shop traded
    months: list = field(default_factory=list)     # [Pnl] of the full months before this one, oldest first
    products: list = field(default_factory=list)
    running_by_category: list = field(default_factory=list)  # [(category, amount in the window)]
    first_sale: date = None       # the first day it sold anything: rates are measured from here, never from before
    payroll_month: float = 0.0    # the monthly salaries of the active employees (Employees page)
    stock_value: float = 0.0      # what all the stock cost
    sales_total: float = 0.0      # all sales so far
    # finished months since opening (at most 3): [("2026-11", owed, paid)]
    salary_periods: list = field(default_factory=list)
    # salaries owed over the window: each person's monthly salary × days employed ÷ 30.44 (None: not known)
    salaries_owed: float = None

    def __post_init__(self):
        _plain(self)
        self.running_by_category = [(c, float(a)) for c, a in self.running_by_category]
        self.salary_periods = [(m, float(o), float(p)) for m, o, p in self.salary_periods]


def analyse(data):
    r = Report()
    today = data.today
    if not data.first_day:
        r.fact("data_days", 0, "days", "days of history")
        r.act("keep_recording_b", "info", 0, ["data_days"], [])
        return r
    r.fact("data_days", (today - data.first_day).days + 1, "days", "days of history")
    trading = (today - data.first_sale).days + 1 if data.first_sale else 0
    r.fact("trading_days", trading, "days", "days since the first sale")
    if data.payroll_month > 0:
        r.fact("payroll_month", data.payroll_month, "money", "the team's monthly salaries (Team page)")
    if data.stock_value > 0:
        r.fact("stock_value", data.stock_value, "money", "what the stock now in the shop cost")

    # ---- too early: nothing is turned into "a month" -----------------------------------------------------------
    if trading < MIN_TRADING_DAYS:
        r.level = "starting"
        r.fact("sales_total", data.sales_total, "money", "all sales so far")
        r.fact("ready_on", (data.first_sale or today) + timedelta(days=MIN_TRADING_DAYS - 1), "day",
               "when the first suggestions about profit appear")
        facts = ["trading_days", "sales_total", "ready_on"] + [f for f in ("stock_value", "payroll_month") if f in r.facts]
        r.act("too_early", "info", 0, facts,
              [(f"{MIN_TRADING_DAYS} days of sales", "fewer days can't say what a month looks like: one good or bad "
                                                     "day would be counted 30 times")])
        _below_cost(r, [p for p in data.products if p.sold > 0], 1.0, totals=True)
        return r

    days = min(WINDOW_DAYS, trading)
    per_month = DAYS_A_MONTH / days
    r.level = "short" if trading < 90 else "full"
    r.fact("window_days", days, "days", "days the numbers are measured over (from the first sale)")
    w = data.window
    sales, gross = w.sales * per_month, w.gross * per_month
    running = w.running * per_month
    # salaries two ways: owed over the window (for the profit so far) and the monthly salaries today (break-even)
    if data.payroll_month > 0:
        salaries = (data.salaries_owed * per_month) if data.salaries_owed is not None else data.payroll_month
        payroll_now = data.payroll_month
    else:
        salaries = payroll_now = w.salaries * per_month
    net = gross + w.other_income * per_month - running - salaries
    margin = (w.gross / w.sales) if w.sales > 0 else 0.0
    r.fact("sales_month", sales, "money", "sales per month")
    r.fact("gross_month", gross, "money", "gross profit per month (sales minus the cost of what was sold)")
    r.fact("net_month", net, "money", "net profit per month (after running costs and salaries)")
    r.fact("gross_margin", margin * 100, "pct", "gross margin: the share of each sale left after the goods' cost")
    r.fact("running_month", running, "money", "running costs per month (rent, bills, transport …)")
    r.fact("salaries_month", salaries, "money", "salaries per month over these days (for the days each person worked)")
    r.fact("payroll_now", payroll_now, "money", "the team's monthly salaries today")
    how_month = [("per month = total of the last {window_days} ÷ {window_days} × 30.44",
                  "counted from the first sale, with the same sales and costs as the Finance page"),
                 ("salaries = each person's monthly salary × the days they were employed ÷ 30.44",
                  "owed whether or not it was paid yet, and only from the day each person started")]

    # ---- salaries of finished months not paid in full -------------------------------------------------------
    unpaid = [(m, o - p) for m, o, p in data.salary_periods if o - p > 0.5]
    if unpaid:
        month, _ = unpaid[-1]
        y, mo = (int(x) for x in month.split("-"))
        r.fact("unpaid_total", sum(a for _, a in unpaid), "money", "salaries of finished months not recorded as paid")
        r.fact("unpaid_month", date(y, mo, 1), "date", "the latest month with salaries not paid in full")
        r.act("salaries_unpaid", "urgent", sum(a for _, a in unpaid), ["unpaid_total", "unpaid_month"],
              [("for each finished month: salaries of the team members who had started − salaries recorded for that month",
                "the month that is still running isn't counted: its salaries aren't due yet")])

    # ---- break-even: the sales that cover running costs and salaries ------------------------------------------
    fixed = running + payroll_now - w.other_income * per_month          # the months ahead: today's team
    if margin > 0 and fixed > 0:
        breakeven = fixed / margin
        r.fact("breakeven_sales", breakeven, "money", "sales per month that cover running costs and salaries")
        how = how_month + [("break-even sales = (running costs + today's monthly salaries − other income) ÷ gross margin",
                            "what a month from now needs to cover")]
        if net < 0:
            r.fact("loss_month", -net, "money", "money lost per month")
            r.fact("sales_gap", breakeven - sales, "money", "more sales per month needed to stop losing money")
            r.act("losing_money", "urgent", -net,
                  ["loss_month", "sales_month", "breakeven_sales", "sales_gap", "gross_margin", "window_days",
                   "payroll_now"], how)
        elif sales >= breakeven:
            r.fact("safety_pct", (sales - breakeven) / sales * 100 if sales else 0, "pct",
                   "how far sales can fall before the business loses money")
            r.act("breakeven_b", "info", 0, ["breakeven_sales", "safety_pct", "sales_month"], how)
    elif net < 0 and sales > 0:
        r.fact("loss_month", -net, "money", "money lost per month")
        r.act("losing_money_margin", "urgent", -net, ["loss_month", "gross_margin", "window_days"], how_month)

    products = [p for p in data.products if p.sold > 0 or p.quantity > 0]

    _below_cost(r, products, per_month)

    # ---- price tests: big sellers with a thin margin ----------------------------------------------------------
    candidates = []
    for p in products:
        if p.sold < MIN_PRODUCT_SALES or p.revenue <= 0 or w.sales <= 0 or p.revenue < p.cost:
            continue
        m = (p.revenue - p.cost) / p.revenue
        if p.revenue / w.sales >= MIN_REVENUE_SHARE and m < margin:
            candidates.append((p, m))
    candidates.sort(key=lambda pm: -pm[0].revenue)
    for i, (p, m) in enumerate(candidates[:2], 1):
        x = PRICE_STEP / 100
        extra = p.revenue * x * per_month                  # same number sold
        drop = x / (m + x) * 100                           # sales may fall this much before it stops paying
        r.fact(f"price{i}_product", p.name, "name", "a product that sells a lot with a thin margin", private=True)
        r.fact(f"price{i}_margin", m * 100, "pct", "its margin")
        r.fact(f"price{i}_step", PRICE_STEP, "pct", "the price rise to test")
        r.fact(f"price{i}_extra", extra, "money", "extra profit per month if as many are sold")
        r.fact(f"price{i}_drop", drop, "pct", "how far its sales can fall before the rise stops paying")
        r.fact(f"price{i}_share", p.revenue / w.sales * 100, "pct", "its share of all sales")
        r.act("raise_price", "goal", extra,
              [f"price{i}_product", f"price{i}_margin", f"price{i}_step", f"price{i}_extra", f"price{i}_drop",
               f"price{i}_share"],
              [("extra profit = its sales a month × 5%", "if the same number are sold"),
               ("break-even fall in sales = rise ÷ (margin + rise)", "the rule for any price change: below this "
                                                                     "fall, the higher price earns more")],
              id=f"price{i}")

    # ---- discounts --------------------------------------------------------------------------------------------
    discounts = sum(p.discount for p in products)
    if discounts > 0 and w.gross > 0 and discounts / w.gross >= 0.05:
        r.fact("discount_month", discounts * per_month, "money", "discounts given per month")
        r.fact("discount_share", discounts / w.gross * 100, "pct", "discounts as a share of gross profit")
        r.act("discounts", "goal", discounts * per_month, ["discount_month", "discount_share"],
              [("discount = (list price − price charged) × quantity", "every discount comes straight off profit")])

    # ---- stock: dead, too much, running out -------------------------------------------------------------------
    dead = [p for p in products if p.quantity > 0 and p.stock_value > 0
            and (p.last_sale is None or (today - p.last_sale).days >= DEAD_DAYS)
            and (p.since is None or (today - p.since).days >= DEAD_DAYS)]
    if dead:
        tied = sum(p.stock_value for p in dead)
        top = max(dead, key=lambda p: p.stock_value)
        if len(dead) > 1:
            r.fact("dead_count", len(dead), "count", f"products in stock with no sale for {DEAD_DAYS} days or more")
        r.fact("dead_value", tied, "money", "what that stock cost: cash tied up")
        r.fact("dead_first", top.name, "name", "the one holding the most cash", private=True)
        r.fact("dead_first_value", top.stock_value, "money", "the cash in it")
        r.act("dead_stock", "goal", tied, ["dead_count", "dead_value", "dead_first", "dead_first_value"],
              [(f"no sale for {DEAD_DAYS} days", "selling it off, even at cost, turns it back into cash")])

    def exposure(p):
        """The days of the window the product was in stock: its pace is measured over these only."""
        return min(days, (today - p.since).days + 1) if p.since else days

    over = []
    for p in products:
        shown = exposure(p)
        if shown < MIN_PRODUCT_DAYS or p.sold < MIN_PRODUCT_SALES:
            continue
        rate = p.sold / shown
        if rate > 0 and p.quantity > 0:
            cover = p.quantity / rate
            if cover > OVERSTOCK_DAYS:
                over.append((p, cover, (cover - TARGET_COVER_DAYS) * rate * p.unit_cost))
    if over:
        over.sort(key=lambda t: -t[2])
        p, cover, extra = over[0]
        if len(over) > 1:
            r.fact("over_count", len(over), "count", f"products with more than {OVERSTOCK_DAYS} days of sales in stock")
        r.fact("over_value", sum(t[2] for t in over), "money", f"cash in stock beyond {TARGET_COVER_DAYS} days of sales")
        r.fact("over_first", p.name, "name", "the product with the most cash beyond that", private=True)
        r.fact("over_first_days", round(cover), "days", "how many days of its sales are in stock")
        r.act("overstock", "goal", sum(t[2] for t in over), ["over_count", "over_value", "over_first", "over_first_days"],
              [("days of stock = quantity ÷ average sold a day", ""),
               (f"cash beyond = (days of stock − {TARGET_COVER_DAYS}) × sold a day × cost", "buy less of it next time")])

    restock = []
    for p in products:
        daily = p.daily[-exposure(p):] if p.daily else []
        if len(daily) < 14 or p.sold < MIN_PRODUCT_SALES:
            continue
        d_mean = sum(daily) / len(daily)
        d_sd = (sum((x - d_mean) ** 2 for x in daily) / (len(daily) - 1)) ** 0.5
        lead = p.lead_days or DEFAULT_LEAD_DAYS
        point = d_mean * lead + SERVICE_LEVEL_Z * d_sd * lead ** 0.5
        if p.quantity <= point:
            order = max(0, d_mean * (lead + COVER_DAYS) - p.quantity)
            restock.append((p, point, order, p.quantity / d_mean if d_mean else 0, lead))
    if restock:
        restock.sort(key=lambda t: t[3])                  # the one that runs out first
        p, point, order, left, lead = restock[0]
        if len(restock) > 1:
            r.fact("restock_count", len(restock), "count", "products at or under their reorder point")
        r.fact("restock_first", p.name, "name", "the one that runs out first", private=True)
        r.fact("restock_first_days", max(round(left), 0), "days", "days until it runs out at its usual pace")
        r.fact("restock_first_order", round(order), "count", "how many to order to cover delivery and a month of sales")
        r.fact("restock_first_point", round(point), "count", "its reorder point (a good minimum level)")
        r.fact("restock_lead", lead, "days", "the supplier's delivery time used")
        facts = ["restock_count", "restock_first", "restock_first_days", "restock_first_order", "restock_first_point",
                 "restock_lead"]
        r.act("restock", "goal", 1e6 - left, facts,
              [("reorder point = sold a day × delivery days + 1.65 × spread of daily sales × √delivery days",
                "enough to last until the delivery arrives on about 95 days in 100"),
               (f"order = sold a day × (delivery days + {COVER_DAYS}) − in stock", ""),
               (f"delivery days: {DEFAULT_LEAD_DAYS} when the supplier's time isn't set", "set it below for each product")])
        r.restock = [(p.sku, p.name, p.lead_days) for p, *_ in restock[:8]]

    # ---- costs and salaries -----------------------------------------------------------------------------------
    if len(data.months) >= 3:
        cost_series = [m.running for m in data.months]
        sale_series = [m.sales for m in data.months]
        c_slope, _ = stats.theil_sen(cost_series)
        s_slope, _ = stats.theil_sen(sale_series)
        c_typ, s_typ = stats.median(cost_series), stats.median(sale_series)
        if c_typ > 0 and c_slope / c_typ >= 0.03 and (s_typ <= 0 or c_slope / c_typ > s_slope / s_typ):
            r.fact("cost_rise_pct", c_slope / c_typ * 100, "pct", "how fast running costs grow per month")
            r.fact("sales_rise_pct", (s_slope / s_typ * 100) if s_typ else 0, "pct", "how fast sales grow per month")
            r.fact("trend_months", len(data.months), "count", "full months looked at")
            r.act("costs_rising", "tip", c_slope, ["cost_rise_pct", "sales_rise_pct", "trend_months"],
                  [("Theil–Sen slope", "the middle value of the slopes between every pair of months: one odd month "
                                       "can't tip it")])
    if data.running_by_category and w.sales > 0:
        cat, amount = max(data.running_by_category, key=lambda ca: ca[1])
        share = amount / w.sales * 100
        if 10 <= share <= 100:            # over 100%: the loss card already says sales don't cover costs
            r.fact("top_cost", cat, "text", "the biggest running cost")
            r.fact("top_cost_month", amount * per_month, "money", "what it costs per month")
            r.fact("top_cost_share", share, "pct", "its share of sales")
            r.act("top_cost", "tip", amount, ["top_cost", "top_cost_month", "top_cost_share"],
                  [("share = this cost ÷ sales, same days", "")])
    # between half and all of the gross profit; above it, the loss card already says sales don't cover the costs
    if gross > 0 and 0.5 <= payroll_now / gross <= 1:
        r.fact("payroll_share", payroll_now / gross * 100, "pct", "today's monthly salaries as a share of gross profit")
        r.act("payroll", "tip", payroll_now, ["payroll_share", "payroll_now", "gross_month"],
              [("share = salaries ÷ gross profit", "above half, each sale has little left after paying the team")])

    # ---- returns ----------------------------------------------------------------------------------------------
    worst = None
    for p in products:
        total = p.sold + p.returned
        if total >= 10 and p.returned / total * 100 >= RETURN_RATE:
            rate = p.returned / total * 100
            if worst is None or rate > worst[1]:
                worst = (p, rate)
    if worst:
        p, rate = worst
        r.fact("return_product", p.name, "name", "the product brought back most often", private=True)
        r.fact("return_rate", rate, "pct", "share of it brought back")
        r.act("returns_b", "tip", rate, ["return_product", "return_rate"],
              [("return rate = brought back ÷ (sold + brought back)", "")])
    return r


def _below_cost(r, products, per_month, totals=False):
    """Products sold for less than they cost. totals=True (early days): the money lost so far, not a month."""
    under = [p for p in products if p.sold > 0 and p.revenue < p.cost]
    if not under:
        return
    loss = sum(p.cost - p.revenue for p in under) * per_month
    worst = max(under, key=lambda p: p.cost - p.revenue)
    if len(under) > 1:
        r.fact("under_count", len(under), "count", "products sold for less than they cost")
    r.fact("under_loss" if not totals else "under_loss_total", loss, "money",
           "money lost on them so far" if totals else "money lost on them per month")
    r.fact("under_first", worst.name, "name", "the product losing the most", private=True)
    r.fact("under_first_cost", worst.cost / worst.sold, "money", "what one of it costs")
    r.fact("under_first_price", worst.revenue / worst.sold, "money", "what one of it was sold for, on average")
    r.act("below_cost", "urgent", loss, ["under_count", "under_loss", "under_loss_total", "under_first",
                                         "under_first_cost", "under_first_price"],
          [("loss = cost of what was sold − what it was sold for", "the cost is the stock's average cost")])
