"""Stock cost: perpetual weighted average cost (IAS 2). Each product keeps a pool (items and their total cost).
Purchases add at what was paid; a sale takes items at the pool's average, the last items taking what is left:

    cost of the items sold = pool value × items sold ÷ items in the pool
    Σ purchases (at cost)  = cost of goods sold + stock value

recost() replays a product's movements in date order after every purchase, sale and correction, so a back-dated
purchase gives the right cost to the sales after it."""
from app.models import StockMovement
from app.utils.money import share_of_total       # total × part ÷ whole, halves up (one rule: app/utils/money.py)


class CostPool:
    """One product's stock at cost.

        pool = CostPool(items=0, value=0, last_unit_cost=100)
        pool.record_all(movements)          # in date order: each sale gets its cost written on it

    In (purchase, opening, a customer's return, made) adds at recorded cost; out (sale, used, loss) at the average;
    sent back to a supplier at what was paid."""

    def __init__(self, items=0, value=0, last_unit_cost=0):
        self.items = items
        self.value = value
        self.last_unit_cost = last_unit_cost         # for items going out of an empty pool
        self.latest_out = None                       # the latest movement that took items out at the average

    @classmethod
    def before_history(cls, product, movements):
        """The pool before the first movement: stock no movement explains counts as opening stock, at the first
        purchase's cost (or the product's)."""
        first_in = next((m for m in movements if m.quantity > 0), None)
        last_unit_cost = first_in.unit_cost if first_in else product.unit_cost
        unexplained = product.quantity - sum(m.quantity for m in movements)
        if unexplained > 0:
            return cls(unexplained, unexplained * last_unit_cost, last_unit_cost)
        return cls(0, 0, last_unit_cost)

    # ------------------------------------------------------------ the three ways stock moves

    def record(self, movement):
        if movement.quantity > 0:
            self.take_in(movement)
        elif movement.quantity < 0 and movement.kind == "purchase_return":
            self.send_back_to_supplier(movement)
        elif movement.quantity < 0:
            self.give_out_at_average(movement)

    def record_all(self, movements):
        for movement in movements:
            self.record(movement)
        return self

    def take_in(self, movement):
        """Purchase, opening stock, a customer's return, what was made: at what it cost, as recorded."""
        if not movement.total_cost:
            movement.total_cost = movement.quantity * movement.unit_cost
        self.items += movement.quantity
        self.value += movement.total_cost
        self.last_unit_cost = movement.unit_cost

    def send_back_to_supplier(self, movement):
        """At what was paid. If that empties the pool with value left over, the rest goes onto the latest item gone
        out, so an empty pool is never worth anything (B = COGS + V + returned still holds)."""
        self.items += movement.quantity
        self.value -= movement.total_cost
        if self.items <= 0 and self.value and self.latest_out is not None:
            last = self.latest_out
            last.total_cost += self.value
            last.unit_cost = share_of_total(last.total_cost, 1, -last.quantity)
            self.value = 0

    def give_out_at_average(self, movement):
        """Sale, used in production, loss: at the pool's average cost; the last items out take whatever is left, so
        nothing is lost to rounding. Writes the movement's cost."""
        count = -movement.quantity
        if self.items <= 0:                          # nothing in the pool (a sale dated before its purchase)
            cost = count * self.last_unit_cost
        elif count >= self.items:                    # the last items take what is left
            cost = self.value + (count - self.items) * self.last_unit_cost
        else:
            cost = share_of_total(self.value, count, self.items)
        movement.total_cost = cost
        movement.unit_cost = share_of_total(cost, 1, count)
        self.items -= count
        self.value -= cost
        self.latest_out = movement


def _in_date_order(movements):
    return sorted(movements, key=lambda m: (m.occurred_on, m.id))


def recost(product, _depth=0):
    """Recompute the cost of every sale of this product and what its stock is worth. The caller commits.
    Manufacturing: when what a production run used changes cost, the run and what it made follow (making.reprice)."""
    moves = (StockMovement.query.filter(StockMovement.product_id == product.id)
             .order_by(StockMovement.occurred_on, StockMovement.id).all())
    before = {m.id: m.total_cost for m in moves if m.kind == "used"}
    pool = CostPool.before_history(product, moves).record_all(moves)
    value = product.stock_cost = pool.value
    changed = {m.production_id for m in moves if m.kind == "used" and m.production_id and before.get(m.id) != m.total_cost}
    if changed:
        from app.routes.business.stock.making import reprice   # (here: making imports this module)
        reprice(changed, _depth)
    return value


def cost_new(product, new_moves):
    """After a purchase or a sale: when the new movements are the latest, the pool just takes them; a back-dated
    entry or a purchase return replays the whole history (recost). product.quantity already includes new_moves."""
    if not new_moves or any(m.kind == "purchase_return" for m in new_moves):
        return recost(product)          # (a return may move value onto an earlier sale: CostPool.send_back_to_supplier)
    ids = [m.id for m in new_moves]
    earliest = min(m.occurred_on for m in new_moves)
    later = (StockMovement.query.filter(StockMovement.product_id == product.id, StockMovement.occurred_on > earliest,
                                        StockMovement.id.notin_(ids)).first())
    if later is not None:                                   # history after this date: the sales after it change
        return recost(product)
    items_before = product.quantity - sum(m.quantity for m in new_moves)
    pool = CostPool(items_before, product.stock_cost, product.unit_cost).record_all(_in_date_order(new_moves))
    product.stock_cost = pool.value
    return pool.value
