"""Sales rules: a sale takes items out of stock (fewest location first, one movement per location) and records
the income, in one transaction. The caller commits."""
from collections import OrderedDict

from sqlalchemy import func

from app.extensions import db
from app.models import Location, Product, Sale, SaleItem, StockMovement, TaxRate, Transaction
from app.routes.business.stock import locations
from app.routes.business.stock.costing import cost_new, recost
from app.utils import taxes
from app.utils.money import fmt
from app.utils.locks import lock_all, locked
from app.utils.tenant import for_business
from app.utils import money
from app.utils.timezones import business_today


WALK_IN = "walk-in customer"


def is_walk_in(customer):
    return " ".join((customer or "").split()).lower() in ("", WALK_IN, "walk-in")


def check_payment(total, received, later=0, customer=""):
    """received: paid when the order was made (None = in full); later: payments recorded afterwards. Returns the
    order's own income entry. Only a named customer may leave part to pay later."""
    if received is None:
        return max(0, total - later)
    if received < 0:
        raise SaleError("The amount received can't be negative.", "paid_now")
    pending = total - later - received
    if pending < 0:
        raise SaleError("That is more than the order's total.", "paid_now")
    if pending and is_walk_in(customer):
        raise SaleError("A walk-in customer pays in full. To pay later, choose a known customer.", "customer")
    return received


class SaleError(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def parse_lines(formdata, currency="RWF"):
    """The sale pop-up's item rows (item_product / item_qty / item_price), prices typed in the currency. Returns
    (lines, raw_rows, error)."""
    from app.utils.money import AmountError, decimals, parse

    ids, qtys, prices = (formdata.getlist(name) for name in ("item_product", "item_qty", "item_price"))
    lines, raw, error = [], [], None
    for pid, qty, price in zip(ids, qtys, prices):
        raw.append({"product_id": pid, "quantity": qty, "unit_price": price})
        if not (pid or "").strip():
            continue
        try:
            lines.append({"product_id": int(pid), "quantity": int(qty), "unit_price": parse(price, currency)})
        except (TypeError, ValueError, AmountError):
            error = ("Each item needs a whole-number quantity and price." if not decimals(currency) else
                     "Each item needs a whole-number quantity and a price (at most 2 decimals).")
    return lines, raw, error


def next_invoice_number(business_id):
    """Highest number used so far + 1 — counting deleted sales too, so numbers are never reused. Counted across
    the company and all its branches: S-INV-12 is one sale in one branch."""
    from app.models import Business
    from app.utils.txno import family

    company_id, ids = family(db.session, business_id)
    # PostgreSQL: two branches saving a sale at the same moment wait in turn (the company row is the lock)
    db.session.query(Business.id).filter(Business.id == company_id).with_for_update().first()
    current = db.session.query(func.max(Sale.number)).filter(Sale.business_id.in_(ids)).scalar() or 0
    deleted = db.session.query(func.max(Business.last_sale_number)).filter(Business.id.in_(ids)).scalar() or 0
    return max(current, deleted) + 1


def _check_lines(lines):
    """{product_id: quantity} for valid lines, or SaleError."""
    if not lines:
        raise SaleError("Add at least one item.")
    needed = OrderedDict()
    for line in lines:
        if line["quantity"] < 1:
            raise SaleError("Each item needs a quantity of at least 1.")
        if line["unit_price"] < 0:
            raise SaleError("Prices can't be negative.")
        if line["product_id"] in needed:
            raise SaleError("The same product is on two rows. Keep one row and change its quantity.")
        needed[line["product_id"]] = line["quantity"]
    if sum(line["quantity"] * line["unit_price"] for line in lines) <= 0:
        raise SaleError("The order total must be more than zero.")
    return needed


def _lock_products(business_id, ids):
    """Lock the products so two cashiers can't sell the same last item at once (utils/locks.py)."""
    return lock_all(Product, business_id, ids)


def lock_sale(sale):
    """The order locked and up to date, before it changes or is paid (two people at once wait in turn)."""
    if locked(sale) is None:
        raise SaleError("Someone just deleted this order. Refresh the page.")
    return sale


def _check_stock(needed, products):
    if any(pid not in products for pid in needed):
        raise SaleError("A product in this order no longer exists. Refresh the page and try again.")
    for product_id, qty in needed.items():
        product = products[product_id]
        if qty > product.quantity:
            raise SaleError(f"Only {product.quantity:,} of {product.name} left in stock.")


def _order_total(user, lines, products):
    """What the customer pays: the lines as typed, plus their tax when it is added on top (utils/taxes.py)."""
    plain = sum(line["quantity"] * line["unit_price"] for line in lines)
    company = user.business.company
    if not taxes.adds_tax(company):
        return plain
    rates = for_business(TaxRate, company.id).all()
    return sum(taxes.line_total(line["quantity"] * line["unit_price"],
                                taxes.rate_for(company, products[line["product_id"]], rates), True) for line in lines)


def _add_lines(user, sale, lines, needed, products, quick=True):
    """Put the items on the sale and take them out of stock, fewest location first. Returns (products now below
    minimum, {product name: [(location, quantity)]})."""
    business = user.business.company          # tax: the company's, for all its branches
    rates = for_business(TaxRate, business.id).all() if business.vat_registered else []
    added = taxes.adds_tax(business)
    for line in lines:
        product = products[line["product_id"]]
        item = SaleItem(
            business_id=sale.business_id, product_id=product.id, product_name=product.name,
            quantity=line["quantity"], unit_price=line["unit_price"], line_total=line["quantity"] * line["unit_price"],
            list_price=product.selling_price,          # the price in Stock now: above or below it shows on Sales
        )
        taxes.apply(item, taxes.rate_for(business, product, rates), added)   # the tax of today, inside or on top
        sale.items.append(item)
    now_low, picks, new_moves = [], {}, {}
    for product_id, qty in needed.items():
        product = products[product_id]
        was_ok = not product.is_low
        try:
            taken = locations.take(product, qty)
        except locations.LocationError as exc:
            raise SaleError(str(exc))
        product.quantity -= qty
        for location, n in taken:
            move = StockMovement(
                business_id=sale.business_id, product_id=product.id, kind="sale", quantity=-n,
                unit_cost=0, total_cost=0, occurred_on=sale.sold_on,        # costed below
                note=f"Sale {sale.invoice_no}", user_id=user.id, location_id=location.id,
            )
            db.session.add(move)
            new_moves.setdefault(product_id, []).append(move)
        picks[product.name] = taken
        if was_ok and product.is_low:
            now_low.append(product)
    db.session.flush()
    for product_id in needed:           # a new sale: the quick way; an edited one: its stock was put back, so all again
        (cost_new(products[product_id], new_moves.get(product_id, [])) if quick else recost(products[product_id]))
    return now_low, picks


def sale_movements(sale):
    """The stock movements a sale made (they carry the invoice number in their note)."""
    return (for_business(StockMovement, sale.business_id)
            .filter(StockMovement.kind == "sale", StockMovement.note == f"Sale {sale.invoice_no}").all())


def sale_transaction(sale):
    return for_business(Transaction, sale.business_id).filter_by(source="sale", source_id=sale.id).first()


def record_sale(user, *, customer, sold_on, notes, lines, paid_now=None):
    """lines: [{"product_id", "quantity", "unit_price"}]. Returns (sale, products now below minimum, places to pick from)."""
    needed = _check_lines(lines)
    products = _lock_products(user.business_id, needed)
    _check_stock(needed, products)
    total = _order_total(user, lines, products)
    received = check_payment(total, paid_now, customer=customer)

    sale = Sale(
        business_id=user.business_id,
        number=next_invoice_number(user.business_id),
        customer_name=" ".join(customer.split()),
        sold_on=sold_on,
        notes=notes,
        total=total,
        paid_amount=received,
        created_by_id=user.id,
    )
    db.session.add(sale)
    db.session.flush()
    now_low, picks = _add_lines(user, sale, lines, needed, products)

    db.session.add(Transaction(
        business_id=user.business_id, kind="sale", category="Sales", description=f"Sale {sale.invoice_no}",
        amount=received, party=sale.customer_name, occurred_on=sold_on, source="sale", source_id=sale.id,
        txn_no=sale.txn_no, created_by_id=user.id,
    ))                    # money received when the order was made; the rest arrives with record_payment()
    from app.routes.business.seen.services import auto_seen   # here to avoid a circular import
    auto_seen(user, "sale", sale.id)
    return sale, now_low, picks


def _put_back(sale, products):
    """Return the sale's items to stock — to the locations they came from (Bulk H/W if that location is gone) —
    and remove its movements. The caller recosts the products (stock/costing.py)."""
    for m in sale_movements(sale):
        product = products.get(m.product_id)
        if product is not None:
            locations.sync(product)
            place = db.session.get(Location, m.location_id) if m.location_id else None
            locations.put(product, place or locations.bulk(product.business_id), -m.quantity)
            product.quantity += -m.quantity
        db.session.delete(m)


def _undo_return(ret, products):
    """Take a customer return out again (its order is being deleted): the items it put back leave stock, its
    movements and refund go."""
    from app.models import StockMovement, Transaction

    for m in for_business(StockMovement, ret.business_id).filter(StockMovement.kind == "sale_return",
                                                                   StockMovement.txn_no == ret.txn_no):
        product = products.get(m.product_id)
        if product is not None and m.quantity > 0:
            n = min(m.quantity, product.quantity)
            locations.take(product, n)
            product.quantity -= n
        db.session.delete(m)
    for tx in for_business(Transaction, ret.business_id).filter(Transaction.source == "sale_return",
                                                                 Transaction.source_id == ret.id):
        from app.routes.business.seen.services import forget

        forget(ret.business_id, "transaction", tx.id)
        db.session.delete(tx)
    db.session.delete(ret)


def _no_returns(sale):
    from app.routes.business.stock.returns import has_returns

    ret = has_returns(sale=sale)
    if ret is not None:
        raise SaleError(f"Items of {sale.invoice_no} came back ({ret.txn_no}), so it can no longer be changed or deleted.")


def update_sale(user, sale, *, customer, sold_on, notes, lines, paid_now=None):
    """Administrators fix a sale: items go back to stock, then the new items come out. Income follows."""
    lock_sale(sale)
    _no_returns(sale)
    needed = _check_lines(lines)
    later = sum(p.amount for p in sale_payments(sale))
    old_ids = {i.product_id for i in sale.items if i.product_id}
    products = _lock_products(user.business_id, set(needed) | old_ids)
    if any(pid not in products for pid in needed):
        raise SaleError("A product in this order no longer exists. Refresh the page and try again.")
    received = check_payment(_order_total(user, lines, products), paid_now, later, customer=customer)
    _put_back(sale, products)
    db.session.flush()
    _check_stock(needed, products)

    sale.items.clear()
    db.session.flush()
    sale.customer_name = " ".join(customer.split())
    sale.sold_on = sold_on
    sale.notes = notes
    now_low, picks = _add_lines(user, sale, lines, needed, products, quick=False)
    sale.total = sum(i.line_total for i in sale.items)
    for product_id in old_ids - set(needed):        # products taken off the sale: their stock is back
        if product_id in products:
            recost(products[product_id])

    tx = sale_transaction(sale)
    if tx is None:
        tx = Transaction(business_id=sale.business_id, kind="sale", category="Sales", source="sale", source_id=sale.id,
                         description=f"Sale {sale.invoice_no}", txn_no=sale.txn_no, created_by_id=sale.created_by_id)
        db.session.add(tx)
    tx.amount, tx.occurred_on, tx.party = received, sale.sold_on, sale.customer_name
    sale.paid_amount = received + later
    return sale, now_low, picks


# ---------------------------------------------------------------- money still to come
def sale_payments(sale):
    """Payments received after the sale for what was left pending, oldest first."""
    return (for_business(Transaction, sale.business_id).filter_by(source="sale_payment", source_id=sale.id)
            .order_by(Transaction.occurred_on, Transaction.id).all())


def record_payment(user, sale, *, amount, paid_on, note=None):
    """The customer pays (part of) what was pending. Cash comes in; profit doesn't change (the sale counted)."""
    lock_sale(sale)                               # two payments at once: the second sees the first
    if amount <= 0:
        raise SaleError("Enter the amount received.", "amount")
    if amount > sale.pending:
        raise SaleError(f"Only {fmt(sale.pending, user.business.currency, True)} is still to be paid.", "amount")
    if paid_on > business_today():
        raise SaleError("The date can't be in the future.", "paid_on")
    if paid_on < sale.sold_on:
        raise SaleError("The payment can't be before the order.", "paid_on")
    tx = Transaction(business_id=sale.business_id, kind="sale", category="Sales", source="sale_payment",
                     source_id=sale.id, amount=amount, occurred_on=paid_on, party=sale.customer_name,
                     description=(f"Payment for {sale.invoice_no}" + (f" — {note.strip()[:80]}" if note and note.strip() else "")),
                     txn_no=sale.txn_no, created_by_id=user.id)
    db.session.add(tx)
    sale.paid_amount = sale.paid + amount
    db.session.flush()
    return tx


def delete_payment(sale, tx):
    lock_sale(sale)
    sale.paid_amount = max(0, sale.paid - tx.amount)
    db.session.delete(tx)


def pending_sales(business_id):
    """Sales a customer still has to pay for, oldest first (accounts receivable)."""
    return (for_business(Sale, business_id).filter(Sale.paid_amount < Sale.total)
            .order_by(Sale.sold_on, Sale.number).all())


def delete_sale(user, sale):
    """Administrators remove a sale made by mistake: items back to stock, income removed.
    The invoice number is not reused, so a gap shows it was deleted.
    Items that came back (returns) go too, as if the order had never been made: everything sold is back in stock
    once, the returns and their refunds are removed from Finance (the route asks for the password first)."""
    from app.models import StockReturn

    lock_sale(sale)
    ids = {i.product_id for i in sale.items if i.product_id}
    products = _lock_products(user.business_id, ids)
    _put_back(sale, products)
    db.session.flush()
    for ret in for_business(StockReturn, sale.business_id).filter(StockReturn.sale_id == sale.id).all():
        _undo_return(ret, products)
    db.session.flush()
    for product in products.values():
        recost(product)
    tx = sale_transaction(sale)
    if tx is not None:
        db.session.delete(tx)
    for payment in sale_payments(sale):         # money received later for it goes too
        db.session.delete(payment)
    from app.models import Business
    from app.routes.business.seen.services import forget

    business = db.session.get(Business, sale.business_id)
    business.last_sale_number = max(business.last_sale_number or 0, sale.number)
    forget(sale.business_id, "sale", sale.id)
    db.session.delete(sale)


# ---------------------------------------------------------------- the figures at the top of Sales
TOP_N = 10                  # Orders → Top customers / Top products: 10 names, the rest as one slice
OTHERS = "Others"


def sales_figures(business_id, today):
    """The Sales page's figures after returns (a return counts on its own day), as the Dashboard and P&L."""
    from collections import defaultdict
    from datetime import date as _date

    from app.models import ReturnLine, StockReturn
    from app.utils.periods import month_start, next_month_start, same_days_last_month

    def net(start, end):
        total, count = (for_business(Sale, business_id).filter(Sale.sold_on >= start, Sale.sold_on < end)
                        .with_entities(func.coalesce(func.sum(Sale.total), 0), func.count(Sale.id)).one())
        back = (for_business(StockReturn, business_id)
                .filter(StockReturn.kind == "sale", StockReturn.occurred_on >= start, StockReturn.occurred_on < end)
                .with_entities(func.coalesce(func.sum(StockReturn.refund), 0)).scalar())
        return int(total or 0) - int(back or 0), int(count or 0)

    from datetime import timedelta

    this_start, next_start = month_start(today), next_month_start(today)
    same_start, same_end = same_days_last_month(today)
    month_total, month_orders = net(this_start, next_start)
    last_total, _ = net(same_start, same_end)
    today_total, today_orders = net(today, today + timedelta(days=1))

    # top customers this year, and top products this month, each after what came back
    year = _date(today.year, 1, 1)
    customers = defaultdict(int)
    for name, amount in (for_business(Sale, business_id).filter(Sale.sold_on >= year)
                         .with_entities(Sale.customer_name, func.sum(Sale.total)).group_by(Sale.customer_name)):
        customers[name] += int(amount or 0)
    for name, refund in (for_business(StockReturn, business_id).join(Sale, StockReturn.sale_id == Sale.id)
                         .filter(StockReturn.kind == "sale", StockReturn.occurred_on >= year)
                         .with_entities(Sale.customer_name, func.sum(StockReturn.refund)).group_by(Sale.customer_name)):
        customers[name] -= int(refund or 0)
    products = defaultdict(int)
    for name, amount in (for_business(SaleItem, business_id).join(Sale, SaleItem.sale_id == Sale.id)
                         .filter(Sale.sold_on >= this_start, Sale.sold_on < next_start)
                         .with_entities(SaleItem.product_name, func.sum(SaleItem.line_total)).group_by(SaleItem.product_name)):
        products[name] += int(amount or 0)
    for name, q, price in (for_business(ReturnLine, business_id).join(StockReturn)
                           .filter(StockReturn.kind == "sale", StockReturn.occurred_on >= this_start,
                                   StockReturn.occurred_on < next_start)
                           .with_entities(ReturnLine.product_name, ReturnLine.quantity, ReturnLine.unit_price)):
        if name in products:
            products[name] -= q * price
    def top(d, n=TOP_N):
        """The n biggest, then the rest together as "Others" (the charts on Orders add up to the whole)."""
        rows = sorted(((name, a) for name, a in d.items() if a > 0), key=lambda r: -r[1])
        return rows[:n] + ([(OTHERS, sum(a for _, a in rows[n:]))] if len(rows) > n else [])
    return {"month_total": month_total, "month_orders": month_orders, "last_total": last_total,
            "today_total": today_total, "today_orders": today_orders,
            "average": money.divide_rounding_half_up(month_total, month_orders),
            "top_customers": top(customers), "top_products": top(products),
            "same_start": same_start, "same_end": same_end}
