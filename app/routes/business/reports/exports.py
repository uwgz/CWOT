"""Data downloads (Reports): every record behind a page, one line each, as PDF or Excel, in the reports' shapes."""
from datetime import datetime, timedelta

from app.models.business.finance import NO_CASH_KINDS
from app.models.business.finance import money_in as money_in_kind
from app.models import Employee, Product, Role, Sale, SalaryPayment, StockMovement, Transaction
from app.routes.business.reports.data import Column, Report, Section, _between, row
from app.routes.business.rentals.services import RENT, overview as rental_overview
from app.utils.tenant import for_business

# key: (title, who may download it, what it lists)
EXPORTS = {
    "sales": ("Orders", Role.MANAGER, "Every order with its customer, total, paid and pending, and every item sold"),
    "stock": ("Stock", Role.MANAGER, "Every product as it is today, and every purchase, order and move of stock in the period"),
    "rentals": ("Rental property", Role.MANAGER, "Every rental item, and every rent received and expense in the period"),
    "transactions": ("Transactions", Role.ADMIN, "Every money entry in the period — income, expenses, stock, property, owner & loans, refunds and salaries — with its number"),
    "employees": ("Team", Role.MANAGER, "Everyone on the team with their contact details and salary, and the salary payments in the period"),
}
KINDS = {"sale": "Sale", "income": "Income", "expense": "Expense", "salary": "Salary", "stock": "Stock bought", "property": "Property bought",
         "fin_in": "Owner & loans in", "fin_out": "Owner & loans out", "refund": "Refund to a customer",
         "refund_in": "Refund from a supplier"}
MOVES = {"opening": "Opening stock", "purchase": "Purchase", "sale": "Order", "audit": "Audit correction"}


def _name(user):
    return user.full_name if user is not None else ""


def sales_data(bid, start, end):
    sales = (_between(for_business(Sale, bid), Sale.sold_on, start, end)
             .order_by(Sale.sold_on, Sale.number).all())
    rows = [row(s.sold_on, s.invoice_no, s.customer_name, len(s.items), s.total, s.paid, s.pending, s.notes or "",
                _name(s.created_by)) for s in sales]
    if sales:
        rows.append(row("Total", f"{len(sales)} orders", "", sum(len(s.items) for s in sales), sum(s.total for s in sales),
                        sum(s.paid for s in sales), sum(s.pending for s in sales), "", "", style="total"))
    items = [row(s.sold_on, s.invoice_no, s.customer_name, i.product_name, i.quantity, i.unit_price, i.line_total)
             for s in sales for i in s.items]
    if items:
        items.append(row("Total", "", "", f"{len(items)} lines", sum(r[4] for r in items), None, sum(r[6] for r in items),
                         style="total"))
    return [Section("Orders", [Column("Date", "date"), Column("No."), Column("Customer"), Column("Items", "int"),
                              Column("Total", "money"), Column("Paid", "money"), Column("Pending", "money"),
                              Column("Notes"), Column("Recorded by")], rows),
            Section("Items sold", [Column("Date", "date"), Column("No."), Column("Customer"), Column("Product"),
                                   Column("Quantity", "int"), Column("Unit price", "money"), Column("Line total", "money")],
                    items)]


def _where(product):
    """Where it is kept: "Shelf A 60 · Back store 140"."""
    return " · ".join(f"{place.name} {qty:,}" for place, qty in product.where)


def stock_data(bid, start, end):
    products = for_business(Product, bid).order_by(Product.is_active.desc(), Product.name).all()
    rows = [row(p.sku, p.name, p.unit, p.quantity, _where(p), p.min_level, p.average_cost, p.stock_value, p.unit_cost,
                p.selling_price, "Removed" if not p.is_active else ("Low" if p.is_low else ("Out" if p.quantity <= 0 else "OK")))
            for p in products]
    if products:
        rows.append(row("Total", f"{len(products)} products", "", sum(p.quantity for p in products if p.is_active), "", None,
                        None, sum(p.stock_value for p in products if p.is_active), None, None, "", style="total"))
    moves = (_between(for_business(StockMovement, bid), StockMovement.occurred_on, start, end)
             .order_by(StockMovement.occurred_on, StockMovement.id).all())
    lines = [row(m.occurred_on, m.txn_no or "", m.product.name if m.product else "", MOVES.get(m.kind, m.kind.title()),
                 m.quantity, m.unit_cost, m.total_cost, m.location.name if m.location else "", m.note or "", _name(m.user))
             for m in moves]
    return [Section("Products (today)", [Column("SKU"), Column("Product"), Column("Unit"), Column("In stock", "int"),
                                         Column("Where"), Column("Minimum", "int"), Column("Average cost", "money"),
                                         Column("Stock value", "money"), Column("Latest cost", "money"),
                                         Column("Selling price", "money"), Column("Status")], rows),
            Section("Stock movements", [Column("Date", "date"), Column("No."), Column("Product"), Column("Kind"),
                                        Column("Quantity", "int"), Column("Unit cost", "money"), Column("Total cost", "money"),
                                        Column("Location"), Column("Note"), Column("By")], lines,
                    note="Purchases and opening stock add to stock; sales take from it at the average cost.")]


def rentals_data(bid, start, end):
    items, stats = rental_overview(bid)
    rows = [row(i.name, i.quantity, i.rate, i.rate_label, i.cost, i.acquired_on, "Rented out" if i.is_active else "Stopped",
                stats[i.id]["income"], stats[i.id]["expenses"], i.breakeven_on) for i in items]
    names = {i.id: i.name for i in items}
    entries = (_between(for_business(Transaction, bid).filter(Transaction.source == RENT), Transaction.occurred_on, start, end)
               .order_by(Transaction.occurred_on, Transaction.id).all())
    lines = [row(t.occurred_on, t.txn_no or "", names.get(t.source_id, ""), "Rent received" if t.kind == "income" else "Expense",
                 t.category, t.description, t.party or "", t.amount if t.kind == "income" else -t.amount) for t in entries]
    if entries:
        lines.append(row("Total", "", "", "", "", f"{len(entries)} entries", "",
                         sum(t.amount if t.kind == "income" else -t.amount for t in entries), style="total"))
    return [Section("Rental items (today)", [Column("Item"), Column("Owned", "int"), Column("Rent", "money"), Column("Charged"),
                                             Column("Cost", "money"), Column("Bought on", "date"), Column("Status"),
                                             Column("Rent received (all time)", "money"), Column("Expenses (all time)", "money"),
                                             Column("Paid for itself on", "date")], rows),
            Section("Rent received and expenses", [Column("Date", "date"), Column("No."), Column("Item"), Column("Kind"),
                                                   Column("Category"), Column("Description"), Column("From / to"),
                                                   Column("Amount", "money")], lines)]


def transactions_data(bid, start, end):
    txs = (_between(for_business(Transaction, bid).filter(Transaction.kind.notin_(NO_CASH_KINDS)), Transaction.occurred_on, start, end)
           .order_by(Transaction.occurred_on, Transaction.id).all())
    rows = [row(t.occurred_on, t.txn_no or "", KINDS.get(t.kind, t.kind), t.category, t.description, t.party or "",
                t.amount if money_in_kind(t.kind) else -t.amount, _name(t.created_by)) for t in txs]
    money_in = sum(t.amount for t in txs if money_in_kind(t.kind))
    money_out = sum(t.amount for t in txs if not money_in_kind(t.kind))
    if txs:
        rows += [row("Money in", "", "", "", f"{sum(1 for t in txs if money_in_kind(t.kind))} entries", "", money_in, "", style="sub"),
                 row("Money out", "", "", "", f"{sum(1 for t in txs if not money_in_kind(t.kind))} entries", "", -money_out, "", style="sub"),
                 row("Net (in − out)", "", "", "", "", "", money_in - money_out, "", style="total")]
    return [Section("Transactions", [Column("Date", "date"), Column("No."), Column("Kind"), Column("Category"),
                                     Column("Description"), Column("From / to"), Column("Amount", "money"),
                                     Column("Recorded by")], rows,
                    note="Money in is positive, money out negative. Sales, stock purchases, salaries and rentals make "
                         "their entries by themselves.")]


def employees_data(bid, start, end):
    team = for_business(Employee, bid).order_by(Employee.status, Employee.first_name, Employee.last_name).all()
    rows = [row(e.full_name, e.job_title, e.email or "", e.phone or "", e.start_date, e.salary,
                e.manager.full_name if e.manager else "", e.user.role_label if e.user else "No sign-in",
                "Left" if e.status == "left" else "Active") for e in team]
    current = [e for e in team if e.status != "left"]
    if current:
        rows.append(row("Monthly payroll", f"{len(current)} people", "", "", None, sum(e.salary for e in current), "", "", "",
                        style="total"))
    pays = (_between(for_business(SalaryPayment, bid), SalaryPayment.paid_on, start, end)
            .order_by(SalaryPayment.paid_on, SalaryPayment.employee_name).all())
    lines = [row(p.paid_on, p.txn_no or "", p.employee_name, p.period_label, p.basic, p.bonus, p.net) for p in pays]
    if pays:
        lines.append(row("Total", "", f"{len(pays)} payments", "", sum(p.basic for p in pays), sum(p.bonus for p in pays),
                         sum(p.net for p in pays), style="total"))
    return [Section("Team members (today)", [Column("Name"), Column("Job"), Column("Email"), Column("Phone"),
                                          Column("Started", "date"), Column("Monthly salary", "money"),
                                          Column("Reports to"), Column("Access"), Column("Status")], rows),
            Section("Salary payments", [Column("Paid on", "date"), Column("No."), Column("Employee"), Column("For"),
                                        Column("Salary", "money"), Column("Bonus", "money"), Column("Total paid", "money")],
                    lines)]


BUILDERS = {"sales": sales_data, "stock": stock_data, "rentals": rentals_data, "transactions": transactions_data,
            "employees": employees_data}


def allowed_exports(user):
    return [(key, title, text) for key, (title, role, text) in EXPORTS.items() if user.has_role(role)]


def build_export(key, business, user, start, end_exclusive, period_label, now=None):
    return Report(key=key, title=f"{EXPORTS[key][0]} data", period=period_label, start=start,
                  end=(end_exclusive - timedelta(days=1)) if end_exclusive else None,
                  sections=BUILDERS[key](business.id, start, end_exclusive), business=business, user=user,
                  generated_at=now or datetime.now())
