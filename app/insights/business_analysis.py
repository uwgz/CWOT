"""BusinessAnalysis: everything AI suggests knows about one business.

    a = BusinessAnalysis.from_database(business)
    a.dates() · a.sales() · a.margins() · a.stock() · a.costs() · a.team() · a.waste() · a.profit()
    a.check_against_finance()   # the same numbers from the Finance page's functions: they must match
    a.report()                  # the suggestions, ready for the page

From the command line: flask ai-analyse <business username>. It reads orders, partners, stock and its movements,
manufacturing waste, Finance entries and employees, and uses the Finance page's own money rules
(finance/rules.py, finance/depreciation.py)."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.insights import business as rules

DAYS_A_MONTH = 30.44
WINDOW_DAYS = 90
COGS_KINDS = ("sale", "audit", "sale_return")       # like finance/profit.py: cost of goods sold


# ---- the inputs: one small record per row, only the fields used ------------------------------------------------

@dataclass
class OrderLine:
    sku: str
    quantity: int
    amount: float                 # what the customer paid for the line
    list_amount: float = None     # the price list's amount (more than amount: a discount)


@dataclass
class Order:
    number: str
    day: date
    customer: str
    status: str
    total: float
    lines: list = field(default_factory=list)


@dataclass
class OrderReturn:
    day: date
    sku: str
    quantity: int
    refund: float                 # money back (lowers sales)
    cost: float                   # what the items are worth in stock (lowers the cost of goods sold)


@dataclass
class StockItem:
    sku: str
    name: str
    in_stock: int
    minimum: int
    unit_cost: float              # average cost of one in stock
    selling_price: float
    stock_value: float
    lead_days: int = None


@dataclass
class Movement:
    day: date
    sku: str
    kind: str                     # opening · purchase · sale · audit · sale_return · used · made
    quantity: int
    cost: float                   # total cost of the movement


@dataclass
class Spoiled:
    day: date
    sku: str
    quantity: int
    cost: float                   # what the spoiled items cost to make


@dataclass
class MoneyEntry:
    day: date
    kind: str                     # sale · income · expense · salary · stock · property · fin_in · fin_out · refund · refund_in
    category: str
    source: str
    amount: float
    months: int = None            # equipment: useful life · an expense paid ahead: months it covers
    covers_from: date = None


@dataclass
class Employee:
    id: int
    started: date
    salary: float                 # a month
    active: bool = True


@dataclass
class SalaryPaid:
    period: str                   # "2026-12"
    employee_id: int
    amount: float                 # the salary part (bonuses left out)


class BusinessAnalysis:
    def __init__(self, *, today, currency, orders=(), returns=(), refunds=None, customers=0, stock=(), movements=(),
                 spoiled=(), money=(), employees=(), salaries_paid=()):
        """refunds: [(day, money back)] per return, as Finance counts them; empty: from the returned lines."""
        from app.utils.money import decimals

        self.today, self.currency = today, currency
        self.unit = 10 ** decimals(currency)     # the Finance page splits in whole units of the currency: so do we
        self.orders, self.returns, self.customer_count = list(orders), list(returns), customers
        self.refunds = list(refunds) if refunds is not None else [(r.day, r.refund) for r in self.returns]
        self._dates = None
        self.items = {s.sku: s for s in stock}
        self.movements, self.spoiled_runs = list(movements), list(spoiled)
        self.money, self.employees, self.salaries_paid = list(money), list(employees), list(salaries_paid)

    # ---- dates ---------------------------------------------------------------------------------------------------

    def dates(self):
        """today, the first sale, the first stock, the first record of any kind, and the window the rates use."""
        if self._dates is None:
            self._dates = self._work_out_dates()
        return self._dates

    def _work_out_dates(self):
        first_sale = min((o.day for o in self.orders), default=None)
        first_stock = min((m.day for m in self.movements if m.kind in ("opening", "purchase", "made")), default=None)
        first_any = min([d for d in (first_sale, first_stock, min((e.day for e in self.money), default=None)) if d],
                        default=None)
        trading = (self.today - first_sale).days + 1 if first_sale else 0
        start = max(first_sale or self.today, self.today - timedelta(days=WINDOW_DAYS - 1))
        return {"today": self.today, "first_sale": first_sale, "first_stock": first_stock, "first_record": first_any,
                "days_of_sales": trading, "window_start": start, "window_end": self.today + timedelta(days=1),
                "window_days": (self.today - start).days + 1}

    def _in(self, day, start=None, end=None):
        d = self.dates()
        return (start or d["window_start"]) <= day < (end or d["window_end"])

    # ---- sales and customers -------------------------------------------------------------------------------------

    def sales(self, start=None, end=None):
        orders = [o for o in self.orders if self._in(o.day, start, end)]
        refunds = sum(amount for day, amount in self.refunds if self._in(day, start, end))
        total = sum(o.total for o in orders) - refunds
        names = {o.customer.strip().lower() for o in orders if o.customer}
        repeat = {}
        for o in orders:
            repeat[o.customer.strip().lower()] = repeat.get(o.customer.strip().lower(), 0) + 1
        return {"sales": total, "orders": len(orders), "refunds": refunds,
                "average_order": (total / len(orders)) if orders else 0.0,
                "customers_named": len(names), "customers_on_partners_page": self.customer_count,
                "returning_customers": sum(1 for n, k in repeat.items() if k > 1 and "walk-in" not in n)}

    # ---- products ------------------------------------------------------------------------------------------------

    def margins(self, start=None, end=None):
        """{sku: {sold, sales, cost, margin %, discount, returned}} — cost: the stock's average cost when sold."""
        out = {}

        def row(sku):
            return out.setdefault(sku, {"sold": 0, "sales": 0.0, "cost": 0.0, "discount": 0.0, "returned": 0})
        for o in self.orders:
            if not self._in(o.day, start, end):
                continue
            for line in o.lines:
                r = row(line.sku)
                r["sold"] += line.quantity
                r["sales"] += line.amount
                if line.list_amount and line.list_amount > line.amount:
                    r["discount"] += line.list_amount - line.amount
        for m in self.movements:
            if m.kind == "sale" and self._in(m.day, start, end):
                row(m.sku)["cost"] += m.cost
        for back in self.returns:
            if self._in(back.day, start, end):
                r = row(back.sku)
                r["sold"] -= back.quantity
                r["returned"] += back.quantity
                r["sales"] -= back.refund
                r["cost"] -= back.cost
        for r in out.values():
            r["margin"] = (r["sales"] - r["cost"]) / r["sales"] * 100 if r["sales"] > 0 else None
        return out

    def stock(self):
        """{sku: {in_stock, value, since, days_in_stock, sold_per_day, days_left, last_sale, daily}} — a product's pace
        counts only the days it was in stock during the window."""
        d = self.dates()
        start, days = d["window_start"], d["window_days"]
        since, last_sale, daily = {}, {}, {}
        for m in self.movements:
            if m.kind in ("opening", "purchase", "made"):
                since[m.sku] = min(since.get(m.sku, m.day), m.day)
            if m.kind == "sale":
                last_sale[m.sku] = max(last_sale.get(m.sku, m.day), m.day)
                if start <= m.day <= self.today:
                    daily.setdefault(m.sku, [0] * days)[(m.day - start).days] += -m.quantity
        out = {}
        for sku, s in self.items.items():
            first = since.get(sku)
            shown = min(days, (self.today - first).days + 1) if first else days
            sold = sum(daily.get(sku, []))
            pace = sold / shown if shown else 0.0
            out[sku] = {"name": s.name, "in_stock": s.in_stock, "value": s.stock_value, "since": first,
                        "days_in_stock": (self.today - first).days + 1 if first else None, "sold_in_window": sold,
                        "sold_per_day": pace, "days_left": (s.in_stock / pace) if pace else None,
                        "last_sale": last_sale.get(sku), "daily": daily.get(sku, [0] * days)}
        return out

    def cogs(self, start=None, end=None):
        """Cost of goods sold, the Finance page's way: sales at average cost, audit corrections, returns back."""
        total = 0.0
        for m in self.movements:
            if m.kind in COGS_KINDS and self._in(m.day, start, end):
                total += m.cost if m.quantity < 0 else -m.cost
        return total

    # ---- money ---------------------------------------------------------------------------------------------------

    def costs(self, start=None, end=None):
        """{"running": {category: amount}, "other_income", "salaries_paid"} for the window, with the Finance page's
        rules: equipment through its monthly depreciation entries, expenses paid ahead month by month, stock and
        financing not at all."""
        from app.routes.business.finance.depreciation import in_period
        from app.routes.business.finance.rules import classify

        d = self.dates()
        start, end = start or d["window_start"], end or d["window_end"]
        running, other, salaries = {}, 0.0, 0.0
        for e in self.money:
            if e.kind == "expense" and (e.months or 1) > 1:      # an expense paid ahead, over the months it covers
                if e.day >= end:
                    continue
                first = (e.covers_from or e.day).replace(day=1)
                share = in_period(round(e.amount * self.unit), e.months, first, start, end) / self.unit
                if share:
                    running[e.category] = running.get(e.category, 0.0) + share
                continue
            if not (start <= e.day < end):
                continue
            where = classify(e.kind, e.category, e.source)
            if where == "running":
                running[e.category] = running.get(e.category, 0.0) + e.amount
            elif where == "other_income":
                other += e.amount
            elif where == "salaries":
                salaries += e.amount
        return {"running": running, "other_income": other, "salaries_paid": salaries}

    # ---- team ----------------------------------------------------------------------------------------------------

    def team(self):
        """employees, monthly salaries, and for each finished month since the first sale (the last 3): owed and paid."""
        active = [e for e in self.employees if e.active]
        d = self.dates()
        opened = d["first_sale"] or self.today
        months, y, m = [], self.today.year, self.today.month
        for _ in range(3):
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
            if (y, m) < (opened.year, opened.month):
                break
            months.append((y, m))
        periods = []
        for y, m in reversed(months):
            key = f"{y}-{m:02d}"
            month_end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
            due = [e for e in active if e.salary > 0 and (e.started or month_end) <= month_end]
            paid = {}
            for p in self.salaries_paid:
                if p.period == key:
                    paid[p.employee_id] = paid.get(p.employee_id, 0.0) + p.amount
            periods.append((key, sum(e.salary for e in due), sum(min(paid.get(e.id, 0.0), e.salary) for e in due)))
        # owed over the window: each person's monthly salary for the days of it they were employed
        owed = 0.0
        for e in active:
            first = max(e.started or d["window_start"], d["window_start"])
            days = (d["window_end"] - first).days
            if days > 0:
                owed += e.salary * days / DAYS_A_MONTH
        return {"employees": len(active), "payroll_month": sum(e.salary for e in active), "periods": periods,
                "owed_in_window": owed}

    def waste(self, start=None, end=None):
        runs = [s for s in self.spoiled_runs if self._in(s.day, start, end)]
        return {"spoiled": sum(s.quantity for s in runs), "cost": sum(s.cost for s in runs)}

    # ---- the profit, per month -------------------------------------------------------------------------------------

    def profit(self):
        d = self.dates()
        days = d["window_days"]
        per_month = DAYS_A_MONTH / days
        s, c, t = self.sales(), self.costs(), self.team()
        cogs = self.cogs()
        running = sum(c["running"].values())
        salaries = t["owed_in_window"] * per_month if t["payroll_month"] > 0 else c["salaries_paid"] * per_month
        return {"days": days, "sales": s["sales"], "cogs": cogs, "gross": s["sales"] - cogs,
                "running": running, "other_income": c["other_income"], "salaries_paid": c["salaries_paid"],
                "per_month": {"sales": s["sales"] * per_month, "gross": (s["sales"] - cogs) * per_month,
                              "running": running * per_month, "salaries": salaries,
                              "net": (s["sales"] - cogs + c["other_income"] - running) * per_month - salaries}}

    def months(self, count=6):
        """The full months since the first sale (at most `count`, oldest first): [{"month": date, "pnl": Pnl}]."""
        opened = self.dates()["first_sale"]
        out = []
        if not opened:
            return out
        y, mo = self.today.year, self.today.month
        for _ in range(count):
            y, mo = (y - 1, 12) if mo == 1 else (y, mo - 1)
            first_day = date(y, mo, 1)
            if first_day < date(opened.year, opened.month, 1) or (first_day == date(opened.year, opened.month, 1)
                                                                   and opened.day > 1):
                break
            nxt = date(y + (mo == 12), mo % 12 + 1, 1)
            cm = self.costs(first_day, nxt)
            out.append({"month": first_day, "pnl": rules.Pnl(
                sales=self.sales(first_day, nxt)["sales"], cogs=self.cogs(first_day, nxt),
                other_income=cm["other_income"], running=sum(cm["running"].values()), salaries=cm["salaries_paid"])})
        out.reverse()
        return out

    # ---- the suggestions -----------------------------------------------------------------------------------------

    def report(self):
        """The suggestions (rules: app/insights/business.py), from this class's numbers."""
        d = self.dates()
        if not d["first_record"]:
            return rules.analyse(rules.BusinessData(self.today, self.currency, None, rules.Pnl()))
        s, c, t = self.sales(), self.costs(), self.team()
        window = rules.Pnl(sales=s["sales"], cogs=self.cogs(), other_income=c["other_income"],
                           running=sum(c["running"].values()), salaries=c["salaries_paid"])
        margins, stock = self.margins(), self.stock()
        products = []
        for i, (sku, item) in enumerate(sorted(self.items.items()), 1):
            m, st = margins.get(sku, {}), stock[sku]
            products.append(rules.Product(
                ref=f"P{i}", name=item.name, sku=sku, quantity=item.in_stock, min_level=item.minimum,
                unit_cost=item.unit_cost, price=item.selling_price, stock_value=item.stock_value,
                lead_days=item.lead_days, sold=m.get("sold", 0), revenue=m.get("sales", 0.0), cost=m.get("cost", 0.0),
                discount=m.get("discount", 0.0), returned=m.get("returned", 0), daily=st["daily"],
                last_sale=st["last_sale"], since=st["since"]))
        months = [m["pnl"] for m in self.months()]
        data = rules.BusinessData(
            self.today, self.currency, d["first_record"], window, months, products,
            sorted(c["running"].items(), key=lambda kv: -kv[1]), first_sale=d["first_sale"],
            payroll_month=t["payroll_month"], stock_value=sum(i.stock_value for i in self.items.values()),
            sales_total=sum(o.total for o in self.orders if o.day <= self.today) - sum(a for _, a in self.refunds),
            salary_periods=t["periods"], salaries_owed=t["owed_in_window"])
        report = rules.analyse(data)
        w = self.waste()
        if w["cost"] > 0 and d["days_of_sales"] >= rules.MIN_TRADING_DAYS:
            per_month = DAYS_A_MONTH / d["window_days"]
            report.fact("waste_count", w["spoiled"], "count", "items spoiled in manufacturing")
            report.fact("waste_month", w["cost"] * per_month, "money", "what spoiled items cost per month")
            report.act("waste", "tip", w["cost"], ["waste_count", "waste_month"],
                       [("cost of spoiled items = spoiled × the run's cost per item made", "")])
        return report

    # ---- the self-check ------------------------------------------------------------------------------------------

    def check_against_finance(self, business_id):
        """[(what, this class, Finance page, same?)] for the window: any difference is a bug to fix before trusting
        the suggestions."""
        from app.routes.business.finance.profit import profit_summary
        from app.utils.money import decimals

        d = self.dates()
        unit = 10 ** decimals(self.currency)
        fin = profit_summary(business_id, d["window_start"], d["window_end"])
        mine = {"sales": self.sales()["sales"], "cost of goods sold": self.cogs(),
                "running costs": sum(self.costs()["running"].values()),
                "other income": self.costs()["other_income"], "salaries paid": self.costs()["salaries_paid"]}
        theirs = {"sales": fin["sales"] / unit, "cost of goods sold": fin["cogs"] / unit,
                  "running costs": fin["running_total"] / unit, "other income": fin["other_income_total"] / unit,
                  "salaries paid": fin["salaries"] / unit}
        return [(k, mine[k], theirs[k], abs(mine[k] - theirs[k]) < 1) for k in mine]

    # ---- reading one branch from the database ----------------------------------------------------------------------

    @classmethod
    def from_database(cls, business, today=None):
        """Only the fields listed at the top, for this branch (business.id); amounts in normal units."""
        from app.models import (Employee as EmployeeRow, Partner, Product, ProductionRun, ReturnLine, SalaryPayment,
                                Sale, SaleItem, StockMovement, StockReturn, Transaction)
        from app.utils.money import decimals
        from app.utils.tenant import for_business
        from app.utils.timezones import zone

        bid = business.id
        unit = 10 ** decimals(business.currency)
        today = today or datetime.now(zone(business.timezone)).date()
        products = {p.id: p for p in for_business(Product, bid)}
        sku = {pid: p.sku for pid, p in products.items()}

        lines = {}
        for it in for_business(SaleItem, bid):
            lines.setdefault(it.sale_id, []).append(OrderLine(
                sku.get(it.product_id, f"#{it.product_name}"), int(it.quantity), int(it.line_total) / unit,
                (int(it.list_price) * int(it.quantity) / unit) if it.list_price is not None else None))
        orders = [Order(s.txn_no, s.sold_on, s.customer_name or "", s.status or "delivered",
                        int(s.total) / unit, lines.get(s.id, []))
                  for s in for_business(Sale, bid).filter(Sale.sold_on <= today)]
        returns = [OrderReturn(r.occurred_on, sku.get(line.product_id, f"#{line.product_name}"), int(line.quantity),
                               int(line.quantity) * int(line.unit_price) / unit, int(line.cost or 0) / unit)
                   for line, r in for_business(ReturnLine, bid).join(StockReturn).filter(StockReturn.kind == "sale")
                   .with_entities(ReturnLine, StockReturn)]
        customers = for_business(Partner, bid).count()
        stock = [StockItem(p.sku, p.name, int(p.quantity), int(p.min_level),
                           (p.stock_cost / p.quantity / unit)
                           if p.quantity > 0 else int(p.unit_cost) / unit,
                           int(p.selling_price) / unit,
                           max(p.stock_cost / unit, 0),
                           p.lead_days)
                 for p in products.values() if p.is_active]
        movements = [Movement(m.occurred_on, sku.get(m.product_id, "?"), m.kind, int(m.quantity), int(m.total_cost or 0) / unit)
                     for m in for_business(StockMovement, bid).filter(StockMovement.occurred_on <= today)]
        spoiled = [Spoiled(r.occurred_on, sku.get(r.product_id, "?"), int(r.spoiled),
                           (int(r.total_cost) * int(r.spoiled) / int(r.made) / unit) if r.made else 0.0)
                   for r in for_business(ProductionRun, bid).filter(ProductionRun.cancelled_at.is_(None),
                                                                    ProductionRun.spoiled > 0)]
        money = [MoneyEntry(t.occurred_on, t.kind, t.category, t.source or "manual", int(t.amount) / unit,
                            t.useful_months, t.covers_from)
                 for t in for_business(Transaction, bid).filter(Transaction.occurred_on <= today)]
        employees = [Employee(e.id, e.start_date or (e.created_at.date() if e.created_at else None),
                              int(e.salary or 0) / unit, e.status != "left")
                     for e in for_business(EmployeeRow, bid)]
        refunds = [(r.occurred_on, int(r.refund or 0) / unit)
                   for r in for_business(StockReturn, bid).filter(StockReturn.kind == "sale")]
        paid = [SalaryPaid(p.period, p.employee_id, int(p.basic or 0) / unit) for p in for_business(SalaryPayment, bid)]
        return cls(today=today, currency=business.currency, orders=orders, returns=returns, refunds=refunds,
                   customers=customers,
                   stock=stock, movements=movements, spoiled=spoiled, money=money, employees=employees,
                   salaries_paid=paid)
