"""Returns. The caller commits.

Sale return (R-S-03): the items come back at what they cost when sold, so sales and cost of goods sold both go down.
The money first comes off what the customer still owes (StockReturn.credited); the rest is a "refund".
Purchase return (R-P-04): the items leave at what was paid for them; the supplier's money back is a "refund_in".

Only the person who recorded it, or an administrator, returns; a sale or purchase with a return can't be edited."""

from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Product, ReturnLine, Role, StockMovement, StockReturn, Transaction
from app.routes.business.stock import locations
from app.routes.business.stock.costing import cost_new
from app.utils.money import next_slice_of_total, share_of_total
from app.utils.tenant import for_business
from app.utils.txno import new_no
from app.utils.timezones import business_today

SALES_RETURNS = "Sales returns"          # Finance category: money paid back to customers
PURCHASE_RETURNS = "Purchase returns"    # Finance category: money back from suppliers


class ReturnError(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def may_return(user, recorded_by_id):
    """The person who recorded it, or an administrator."""
    return user.has_role(Role.ADMIN) or (recorded_by_id is not None and recorded_by_id == user.id)


# Why items come back (from a customer) or go back (to a supplier): picked from this list, nothing typed
REASONS = ("Damaged", "Wrong item", "Expired", "Not wanted")


def _check(occurred_on, since, reason):
    if occurred_on is None:
        raise ReturnError("Pick the date of the return.", "occurred_on")
    if occurred_on > business_today():
        raise ReturnError("The date can't be in the future.", "occurred_on")
    if occurred_on < since:
        raise ReturnError("A return can't be before what it returns.", "occurred_on")
    if (reason or "").strip() not in REASONS:
        raise ReturnError("Pick a reason.", "reason")


# ---------------------------------------------------------------- what was already returned
def sale_returned(sale_ids):
    """{sale item id: quantity already returned} for these sales (one database question)."""
    if not sale_ids:
        return {}
    rows = (db.session.query(ReturnLine.sale_item_id, db.func.sum(ReturnLine.quantity)).join(StockReturn)
            .filter(StockReturn.kind == "sale", StockReturn.sale_id.in_(list(sale_ids)))
            .group_by(ReturnLine.sale_item_id).all())
    return {item_id: int(q or 0) for item_id, q in rows}


def sale_returns(sale_ids):
    """{sale id: {"quantity", "refund", "numbers"}} for the Sales list."""
    out = {}
    if not sale_ids:
        return out
    for r in (StockReturn.query.options(selectinload(StockReturn.lines))
              .filter(StockReturn.kind == "sale", StockReturn.sale_id.in_(list(sale_ids))).order_by(StockReturn.id)):
        row = out.setdefault(r.sale_id, {"quantity": 0, "refund": 0, "numbers": []})
        row["quantity"] += r.quantity
        row["refund"] += r.refund
        row["numbers"].append(r.txn_no)
    return out


def purchase_returned(movement_ids):
    """{purchase movement id: {"quantity", "refund", "numbers"}} for the Purchases list."""
    out = {}
    if not movement_ids:
        return out
    for r in (StockReturn.query.options(selectinload(StockReturn.lines))
              .filter(StockReturn.kind == "purchase", StockReturn.purchase_id.in_(list(movement_ids)))
              .order_by(StockReturn.id)):
        row = out.setdefault(r.purchase_id, {"quantity": 0, "refund": 0, "numbers": []})
        row["quantity"] += r.quantity
        row["refund"] += r.refund
        row["numbers"].append(r.txn_no)
    return out


def has_returns(sale=None, purchase=None):
    q = StockReturn.query
    q = q.filter(StockReturn.sale_id == sale.id) if sale is not None else q.filter(StockReturn.purchase_id == purchase.id)
    return q.first()


# ---------------------------------------------------------------- a customer brings items back
def return_sale(user, sale, wanted, *, occurred_on, reason):
    """wanted: {sale item id: quantity coming back}. Returns the StockReturn."""
    _check(occurred_on, sale.sold_on, reason)
    items = {i.id: i for i in sale.items}
    wanted = {int(k): int(v) for k, v in wanted.items() if v}
    if not wanted:
        raise ReturnError("Enter how many are returned.", "lines")
    already = sale_returned([sale.id])
    for item_id, qty in wanted.items():
        item = items.get(item_id)
        if item is None:
            raise ReturnError("That item is not on this sale.", "lines")
        left = item.quantity - already.get(item_id, 0)
        if qty < 0 or qty > left:
            raise ReturnError(f"{item.product_name}: at most {left:,}.", "lines")
        if item.product_id is None:
            raise ReturnError(f"{item.product_name} is no longer in your stock list, so it can't come back into stock.", "lines")

    bid = sale.business_id
    ret = StockReturn(business_id=bid, kind="sale", txn_no=new_no(bid, "sale_return"), sale_id=sale.id,
                      occurred_on=occurred_on, reason=reason.strip()[:200], user_id=user.id)
    db.session.add(ret)
    db.session.flush()
    products = {p.id: p for p in for_business(Product, bid).filter(Product.id.in_({items[i].product_id for i in wanted}))
                .order_by(Product.id).with_for_update().populate_existing()}
    hallway = locations.bulk(bid)
    sold = {}            # product id: (items sold, what they cost) on this sale
    for m in (for_business(StockMovement, bid)
              .filter(StockMovement.kind == "sale", StockMovement.note == f"Sale {sale.invoice_no}")):
        n, c = sold.get(m.product_id, (0, 0))
        sold[m.product_id] = (n + -m.quantity, c + (m.total_cost or 0))
    refund = 0
    for item_id, qty in wanted.items():
        item = items[item_id]
        product = products[item.product_id]
        n, c = sold.get(product.id, (0, 0))
        before = already.get(item_id, 0)          # came back earlier: the shares add up to the sale's cost exactly
        cost = next_slice_of_total(c, before, qty, n) if n else qty * product.average_cost
        locations.sync(product)
        locations.put(product, hallway, qty)
        product.quantity += qty
        move = StockMovement(business_id=bid, product_id=product.id, kind="sale_return", quantity=qty,
                             unit_cost=share_of_total(cost, 1, qty), total_cost=cost, occurred_on=occurred_on, txn_no=ret.txn_no,
                             note=f"Returned from {sale.invoice_no}: {ret.reason}"[:255], user_id=user.id,
                             location_id=hallway.id)
        db.session.add(move)
        db.session.flush()
        cost_new(product, [move])
        ret.lines.append(ReturnLine(business_id=bid, sale_item_id=item.id, product_id=product.id,
                                    product_name=item.product_name, quantity=qty, unit_price=item.unit_price, cost=cost))
        refund += share_of_total(item.line_total, qty, item.quantity)          # with its tax, inside or on top
    ret.refund = refund
    # part unpaid: the return comes off what is owed first, the rest is paid back
    owed = max(0, sale.pending)
    credit = min(owed, refund)
    if credit:
        ret.credited = credit
        sale.paid_amount = sale.paid + credit
    cash = refund - credit
    if cash:
        db.session.add(Transaction(
            business_id=bid, kind="refund", category=SALES_RETURNS, amount=cash, occurred_on=occurred_on,
            party=sale.customer_name, description=f"Return {ret.txn_no} of {sale.invoice_no} — {ret.reason}"[:200],
            source="sale_return", source_id=ret.id, txn_no=ret.txn_no, created_by_id=user.id))
    return ret


# ---------------------------------------------------------------- items sent back to a supplier
def return_purchase(user, movement, *, quantity, occurred_on, reason):
    """Send back `quantity` of a purchase. Returns the StockReturn."""
    _check(occurred_on, movement.occurred_on, reason)
    if movement.kind not in ("purchase", "opening"):
        raise ReturnError("Only a purchase can be sent back.")
    bid = movement.business_id
    product = for_business(Product, bid).filter(Product.id == movement.product_id).with_for_update().populate_existing().first()
    done = purchase_returned([movement.id]).get(movement.id, {}).get("quantity", 0)
    left = movement.quantity - done
    if not quantity or quantity < 1:
        raise ReturnError("Enter how many go back.", "quantity")
    if quantity > left:
        raise ReturnError(f"At most {left:,}.", "quantity")
    if quantity > product.quantity:
        raise ReturnError(f"Only {product.quantity:,} {product.name} are in stock now (the others were sold or used).", "quantity")

    ret = StockReturn(business_id=bid, kind="purchase", txn_no=new_no(bid, "purchase_return"), purchase_id=movement.id,
                      occurred_on=occurred_on, reason=reason.strip()[:200], user_id=user.id)
    db.session.add(ret)
    hallway = locations.bulk(bid)
    # their share of the purchase total, so returning all of it gives back exactly what was paid (333 + 333 + 334)
    paid = movement.total_cost or movement.quantity * movement.unit_cost
    cost = next_slice_of_total(paid, done, quantity, movement.quantity)
    moves = []
    for location, n in locations.take(product, quantity, first=hallway):
        share = share_of_total(cost, n, quantity)
        moves.append(StockMovement(business_id=bid, product_id=product.id, kind="purchase_return", quantity=-n,
                                   unit_cost=share_of_total(cost, 1, quantity), total_cost=share, occurred_on=occurred_on,
                                   txn_no=ret.txn_no, note=f"Sent back from {movement.txn_no or 'a purchase'}: {ret.reason}"[:255],
                                   user_id=user.id, location_id=location.id))
    if moves:                                              # rounding: the shares add up to the cost exactly
        moves[-1].total_cost += cost - sum(m.total_cost for m in moves)
    for m in moves:
        db.session.add(m)
    product.quantity -= quantity
    db.session.flush()
    cost_new(product, moves)
    ret.lines.append(ReturnLine(business_id=bid, product_id=product.id, product_name=product.name, quantity=quantity,
                                unit_price=share_of_total(cost, 1, quantity), cost=cost))
    ret.refund = cost
    db.session.flush()
    db.session.add(Transaction(
        business_id=bid, kind="refund_in", category=PURCHASE_RETURNS, amount=cost, occurred_on=occurred_on,
        description=f"{product.name} × {quantity:,} sent back ({movement.txn_no or 'purchase'}) — {ret.reason}"[:200],
        source="purchase_return", source_id=ret.id, txn_no=ret.txn_no, created_by_id=user.id))
    return ret


def sale_lines_for_return(sale, returned=None):
    """The Return pop-up's rows: each item of the sale, how many were sold, already came back, and what one cost the
    customer (its tax included when it was added on top)."""
    returned = sale_returned([sale.id]) if returned is None else returned
    return [{"id": i.id, "name": i.product_name, "sold": i.quantity, "returned": returned.get(i.id, 0),
             "price": share_of_total(i.line_total, 1, i.quantity), "in_stock_list": i.product_id is not None}
            for i in sale.items]
