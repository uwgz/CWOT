"""Financial reports as plain data (title, period, sections of rows), drawn by pdf.py and excel.py. Amounts come from
the pages' own functions. Column kinds: "text", "money" (smallest unit), "int", "pct", "date"; a styled row is
{"cells": [...], "style": "total" | "head" | "sub"}."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.models.business.finance import NO_CASH_KINDS
from app.models.business.finance import money_in as money_in_kind
from app.models import Attendance, Business, Employee, Product, Role, Sale, SalaryPayment, Transaction
from app.routes.business.finance.depreciation import equipment
from app.routes.business.finance.profit import profit_by_product, profit_summary
from app.routes.business.sales.services import pending_sales
from app.routes.business.rentals.services import overview as rental_overview
from app.utils.tenant import for_business
from app.utils.timezones import zone
from app.extensions import db
from app.models.mixins import as_utc
from app.utils import money

# key: (title, who may download it, what it shows)
REPORTS = {
    "profit": ("Profit and loss", Role.ADMIN, "Sales, cost of goods sold, other income, running costs, salaries and net profit"),
    "cash": ("Cash flow", Role.ADMIN, "All money in and out by category, financing included"),
    "sales": ("Orders", Role.MANAGER, "Every order with its customer and total, and the products that sold"),
    "stock": ("Stock valuation", Role.MANAGER, "What is in stock today and what it cost (weighted average cost)"),
    "salaries": ("Salaries", Role.ADMIN, "Salary payments: salary, bonus and total for each person"),
    "rentals": ("Rentals", Role.MANAGER, "Each rental item: rent received, expenses and how much of its cost is back"),
    "full": ("Full financial report", Role.ADMIN, "All of the above in one file"),
    "attendance": ("Attendance", Role.MANAGER, "When each person clocked in and out, day by day, and the hours worked"),
}
# What the Reports page explains about each one: what is in it, and how the period works for it
DETAILS = {
    "profit": ["Gross profit (sales − cost of goods sold) and net profit after running costs and salaries",
               "The profit margin, and each running-cost category with its total"],
    "cash": ["Money in and money out, grouped by category",
             "Loans, owner money and repayments are shown apart from trading",
             "Net cash flow: more in than out, or the other way round"],
    "sales": ["Date, invoice number, customer and total of each order",
              "The best-selling products, with quantities and amounts"],
    "stock": ["Each product: quantity, average cost and value, and where it is kept",
              "Products below their minimum are marked",
              "Always as of today, whatever period you choose"],
    "salaries": ["Each payment: who, which month, salary, bonus and total",
                 "Paid and still to pay for the period"],
    "rentals": ["Each item you rent out: rent received and its expenses",
                "How much of what it cost has come back so far",
                "Always as of today, whatever period you choose"],
    "full": ["Profit and loss, cash flow, orders, stock, salaries and rentals",
             "One PDF with a page per report, or one Excel file with a sheet per report"],
    "attendance": ["Each person, each day: first clock-in, last clock-out and the hours worked",
                   "Days where someone forgot to clock out are marked",
                   "A total per person: days worked and hours"],
}
FULL_ORDER = ("profit", "cash", "sales", "stock", "salaries", "rentals")


@dataclass
class Column:
    label: str
    kind: str = "text"


@dataclass
class Section:
    title: str
    columns: list
    rows: list = field(default_factory=list)
    note: str = ""


@dataclass
class Report:
    key: str
    title: str
    period: str
    start: date | None
    end: date | None               # inclusive, for printing
    sections: list
    business: object = None
    user: object = None
    generated_at: datetime | None = None
    closing: object = None         # optional: a function(width) -> flowables drawn after the last section (PDF only)


def row(*cells, style=None):
    return {"cells": list(cells), "style": style} if style else list(cells)


def _between(q, column, start, end):
    if start:
        q = q.filter(column >= start)
    if end:
        q = q.filter(column < end)
    return q


# ---------------------------------------------------------------- one builder per report
def profit_sections(bid, start, end):
    s = profit_summary(bid, start, end)
    pct = (lambda v: v * 100 / s["sales"]) if s["sales"] else (lambda v: None)
    lines = ([row("Sales before returns", s["sales"] + s["returns"], pct(s["sales"] + s["returns"])),
              row("Returned by customers (R)", -s["returns"], pct(s["returns"]))] if s["returns"] else [])
    lines += [row("Sales (S)" if not s["returns"] else "Sales after returns (S)", s["sales"], pct(s["sales"])),
             row("Cost of goods sold (COGS)", -s["cogs"], pct(s["cogs"])),
             row("Gross profit (GP = S − COGS)", s["gross"], s["gross_margin"], style="total")]
    if s.get("tax_inside"):
        lines.insert(len(lines) - 2, row("   of which tax inside the sales (VAT …)", s["tax_inside"], pct(s["tax_inside"])))
    if s["other_income"]:
        lines.append(row("Other income (O)", None, None, style="head"))
        lines += [row(f"   {cat}", amount, pct(amount)) for cat, amount in s["other_income"]]
    if s["running"]:
        lines.append(row("Running costs (OpEx)", None, None, style="head"))
        lines += [row(f"   {cat}", -amount, pct(amount)) for cat, amount in s["running"]]
    lines += [row("Salaries (W)", -s["salaries"], pct(s["salaries"])),
              row("Net profit (NP = GP + O − OpEx − W)", s["net"], pct(s["net"]), style="total")]
    statement = Section("Profit and loss", [Column("Line"), Column("Amount", "money"), Column("% of sales", "pct")], lines,
                        note="Every % is of sales. The net margin on the Finance page divides by sales + other income instead. Owner investment, loans and owner "
                             "withdrawals are financing: in the cash flow, not in profit.")
    by_product = profit_by_product(bid, start, end, limit=None)
    products = Section("Profit by product",
                       [Column("Product"), Column("Sold", "int"), Column("Revenue", "money"), Column("Cost of goods sold", "money"),
                        Column("Gross profit", "money"), Column("Margin", "pct")],
                       [row(p["name"], p["quantity"], p["revenue"], p["cost"], p["profit"], p["margin"]) for p in by_product])
    if by_product:
        revenue, profit = sum(p["revenue"] for p in by_product), sum(p["profit"] for p in by_product)
        products.rows.append(row("Total", sum(p["quantity"] for p in by_product), revenue,
                                 sum(p["cost"] for p in by_product), profit,
                                 (profit * 100 / revenue) if revenue else None, style="total"))
    gear = equipment(bid, start, end)
    assets = Section("Equipment and depreciation",
                     [Column("Bought on", "date"), Column("Equipment"), Column("Cost", "money"), Column("Life (months)", "int"),
                      Column("Depreciation in period", "money"), Column("Depreciation to date", "money"),
                      Column("Book value", "money")],
                     [row(i.tx.occurred_on, i.tx.description, i.tx.amount, i.months, i.in_period, i.to_date, i.book_value)
                      for i in gear],
                     note="Straight-line: cost ÷ useful life in months, one depreciation entry in Finance for each month "
                          "that is over, from the month it was bought. Book value = cost − depreciation to date.")
    if gear:
        assets.rows.append(row("Total", "", sum(i.tx.amount for i in gear), None, sum(i.in_period for i in gear),
                               sum(i.to_date for i in gear), sum(i.book_value for i in gear), style="total"))
    return [statement, products] + ([assets] if gear else [])


def cash_sections(bid, start, end):
    money_in, money_out = defaultdict(int), defaultdict(int)
    financing = set()                                    # categories of owner & loans entries
    q = _between(for_business(Transaction, bid).filter(Transaction.kind.notin_(NO_CASH_KINDS)), Transaction.occurred_on, start, end)
    for kind, category, amount in q.with_entities(Transaction.kind, Transaction.category, Transaction.amount):
        (money_in if money_in_kind(kind) else money_out)["Salaries" if kind == "salary" else category] += amount
        if kind in ("fin_in", "fin_out"):
            financing.add(category)
    total_in, total_out = sum(money_in.values()), sum(money_out.values())

    def block(title, data, sign, financing):
        out = [row(title, None, style="head")]
        ordinary = sorted(((c, a) for c, a in data.items() if c not in financing), key=lambda r: -r[1])
        out += [row(f"   {c}", sign * a) for c, a in ordinary]
        fin = sorted(((c, a) for c, a in data.items() if c in financing), key=lambda r: -r[1])
        out += [row(f"   {c} (financing)", sign * a) for c, a in fin]
        return out

    rows = block("Money in (M in)", money_in, 1, financing) + [row("Total money in", total_in, style="sub")]
    rows += block("Money out (M out)", money_out, -1, financing) + [row("Total money out", -total_out, style="sub")]
    rows.append(row("Net cash flow (NCF = M in − M out)", total_in - total_out, style="total"))
    return [Section("Cash flow", [Column("Line"), Column("Amount", "money")], rows,
                    note="Counted on the day money moved: stock bought counts in full when paid, and owner investment, "
                         "loans and withdrawals are included.")]


def sales_sections(bid, start, end):
    sales = _between(for_business(Sale, bid), Sale.sold_on, start, end).order_by(Sale.sold_on, Sale.number).all()
    from app.routes.business.stock.returns import sale_returns

    back = sale_returns([s.id for s in sales])               # what customers brought back of each sale (any day)
    rows = [row(s.sold_on, s.invoice_no, s.customer_name, sum(i.quantity for i in s.items), s.total,
                back.get(s.id, {}).get("refund", 0), s.paid, s.pending) for s in sales]
    total = sum(s.total for s in sales)
    if sales:
        rows.append(row("Total", f"{len(sales)} sales", "", sum(r[3] for r in rows), total,
                        sum(r[5] for r in rows), sum(s.paid for s in sales), sum(s.pending for s in sales), style="total"))
        rows.append(row("Average sale (S ÷ N)", "", "", None, money.divide_rounding_half_up(total, len(sales)), None, None, None,
                        style="sub"))
    by_customer = defaultdict(lambda: [0, 0])
    for s in sales:
        by_customer[s.customer_name][0] += 1
        by_customer[s.customer_name][1] += s.total
    customers = sorted(by_customer.items(), key=lambda kv: -kv[1][1])
    owed = pending_sales(bid)
    waiting = [row(s.sold_on, s.invoice_no, s.customer_name, s.total, s.paid, s.pending) for s in owed]
    if owed:
        waiting.append(row("Total", f"{len(owed)} sales", "", sum(s.total for s in owed), sum(s.paid for s in owed),
                           sum(s.pending for s in owed), style="total"))
    return [Section("Orders", [Column("Date", "date"), Column("No."), Column("Customer"), Column("Items", "int"),
                              Column("Total", "money"), Column("Returned", "money"), Column("Paid", "money"),
                              Column("Pending", "money")], rows,
                    note="Sales count in profit when they are made; pending money arrives later as payments. Returned: "
                         "what customers brought back of that sale (it counts off sales on the day it came back); a "
                         "return on a sale not fully paid first comes off what was owed, so Paid includes it."),
            Section("Waiting for payment (today)", [Column("Date", "date"), Column("No."), Column("Customer"),
                                                    Column("Total", "money"), Column("Paid so far", "money"),
                                                    Column("Still to pay", "money")], waiting),
            Section("Orders by customer", [Column("Customer"), Column("Orders", "int"), Column("Total", "money"),
                                          Column("Share", "pct")],
                    [row(name, n, t, (t * 100 / total) if total else None) for name, (n, t) in customers])]


def stock_sections(bid, start=None, end=None):
    products = for_business(Product, bid).filter(Product.is_active.is_(True)).order_by(Product.name).all()
    rows = [row(p.sku, p.name, p.quantity, p.average_cost, p.stock_value, p.unit_cost, p.selling_price, p.min_level,
                "Low" if p.is_low else ("Out" if p.quantity <= 0 else "OK")) for p in products]
    if products:
        rows.append(row("Total", f"{len(products)} products", sum(p.quantity for p in products), None,
                        sum(p.stock_value for p in products), None, None, None, "", style="total"))
    return [Section("Stock valuation (today)",
                    [Column("SKU"), Column("Product"), Column("In stock", "int"), Column("Average cost", "money"),
                     Column("Stock value", "money"), Column("Latest cost", "money"), Column("Selling price", "money"),
                     Column("Minimum", "int"), Column("Status")], rows,
                    note="Stock value V = Σ items in stock × average cost (weighted average cost). Latest cost is what "
                         "one item cost in the most recent purchase; the Price calculator starts from it.")]


def salary_sections(bid, start, end):
    pays = (_between(for_business(SalaryPayment, bid), SalaryPayment.paid_on, start, end)
            .order_by(SalaryPayment.paid_on, SalaryPayment.employee_name).all())
    rows = [row(p.paid_on, p.txn_no or "", p.employee_name, p.period_label, p.basic, p.bonus, p.net) for p in pays]
    if pays:
        rows.append(row("Total", "", f"{len(pays)} payments", "", sum(p.basic for p in pays), sum(p.bonus for p in pays),
                        sum(p.net for p in pays), style="total"))
    team = for_business(Employee, bid).order_by(Employee.first_name).all()
    payroll = [e for e in team if getattr(e, "status", "active") != "left"]
    roster = [row(e.full_name, e.job_title, e.salary) for e in payroll]
    if payroll:
        roster.append(row("Monthly payroll (Σ w)", f"{len(payroll)} people", sum(e.salary for e in payroll), style="total"))
    return [Section("Salary payments", [Column("Paid on", "date"), Column("No."), Column("Employee"), Column("For"),
                                        Column("Salary (w)", "money"), Column("Bonus (b)", "money"),
                                        Column("Total paid (w + b)", "money")], rows),
            Section("Monthly payroll (today)", [Column("Employee"), Column("Job"), Column("Monthly salary", "money")], roster)]


def rental_sections(bid, start=None, end=None):
    items, stats = rental_overview(bid)
    rows = []
    for i in items:
        s = stats[i.id]
        status = ("Paid for itself" + (f" on {i.breakeven_on:%d %b %Y}" if i.breakeven_on else "")) if s["paid_back"] and i.cost > 0 \
            else ("No cost entered" if i.cost <= 0 else (f"About {s['estimate_label']}" if s["estimate_label"] else "Not earning yet"))
        rows.append(row(i.name, i.quantity, i.rate, i.rate_label, i.cost, s["income"], s["expenses"], s["net"],
                        s["paid_pct"] if i.cost > 0 else None, status))
    if items:
        rows.append(row("Total", sum(i.quantity for i in items), None, "", sum(i.cost for i in items),
                        sum(stats[i.id]["income"] for i in items), sum(stats[i.id]["expenses"] for i in items),
                        sum(stats[i.id]["net"] for i in items), None, "", style="total"))
    return [Section("Rentals (since each item was bought)",
                    [Column("Item"), Column("Owned", "int"), Column("Rent", "money"), Column("Charged"),
                     Column("Cost (K)", "money"), Column("Rent received", "money"), Column("Expenses", "money"),
                     Column("Earned (E)", "money"), Column("Paid back (E ÷ K)", "pct"), Column("Break-even")], rows,
                    note="E = rent received − its expenses. An item has paid for itself when E ≥ K.")]


def _hm(seconds):
    minutes = int(seconds) // 60
    return f"{minutes // 60}:{minutes % 60:02d}"


def attendance_sections(bid, start, end, now=None):
    """Clock in / clock out (Dashboard → Clock in): one row per person per day, then a total per person."""
    business = db.session.get(Business, bid)
    tz = zone(getattr(business, "timezone", None))
    now = now or datetime.now(tz)
    today = now.astimezone(tz).date()
    rows_db = (_between(for_business(Attendance, bid), Attendance.day, start, end)
               .order_by(Attendance.day, Attendance.user_name, Attendance.clock_in).all())
    days = defaultdict(list)                          # (day, person) -> their stretches that day
    for a in rows_db:
        days[(a.day, a.user_id or a.user_name, a.user_name)].append(a)
    rows, people = [], defaultdict(lambda: {"days": 0, "seconds": 0, "missing": 0})
    for (day, _, name), parts in days.items():
        open_now = [p for p in parts if p.is_open and day == today]
        missing = [p for p in parts if p.is_open and day != today]
        closed = [p for p in parts if not p.is_open]
        seconds = sum(p.seconds() for p in closed) + sum(p.seconds(now) for p in open_now)
        last_out = max((as_utc(p.clock_out) for p in closed), default=None)
        note = ("Still clocked in" if open_now else "No clock-out" if missing else
                (f"{len(parts)} times in" if len(parts) > 1 else ""))
        rows.append(row(day, name, f"{as_utc(parts[0].clock_in).astimezone(tz):%H:%M}",
                        "" if open_now or missing or not last_out else f"{as_utc(last_out).astimezone(tz):%H:%M}",
                        _hm(seconds), note))
        p = people[name]
        p["days"] += 1
        p["seconds"] += seconds
        p["missing"] += 1 if missing else 0
    if rows:
        rows.append(row("Total", f"{len(people)} people", "", "", _hm(sum(p["seconds"] for p in people.values())),
                        "", style="total"))
    summary = [row(name, p["days"], _hm(p["seconds"]), _hm(p["seconds"] / p["days"]) if p["days"] else "0:00", p["missing"])
               for name, p in sorted(people.items())]
    return [Section("Attendance by day", [Column("Date", "date"), Column("Person"), Column("Clock in"),
                                          Column("Clock out"), Column("Hours (h:mm)"), Column("Note")], rows,
                    note="Times are in the business's time zone. Hours add up every stretch between a clock-in and "
                         "its clock-out; a day with no clock-out counts only the stretches that were closed."),
            Section("Attendance by person", [Column("Person"), Column("Days", "int"), Column("Hours (h:mm)"),
                                             Column("Average a day"), Column("Days with no clock-out", "int")], summary)]


BUILDERS = {"profit": profit_sections, "cash": cash_sections, "sales": sales_sections, "stock": stock_sections,
            "salaries": salary_sections, "rentals": rental_sections,
            "attendance": attendance_sections}


def build(key, business, user, start, end_exclusive, period_label, now=None):
    """The report `key` for [start, end_exclusive) — None = no limit."""
    keys = FULL_ORDER if key == "full" else (key,)
    sections = []
    for k in keys:
        sections += BUILDERS[k](business.id, start, end_exclusive)
    return Report(key=key, title=REPORTS[key][0], period=period_label, start=start,
                  end=(end_exclusive - timedelta(days=1)) if end_exclusive else None,
                  sections=sections, business=business, user=user, generated_at=now or datetime.now())
