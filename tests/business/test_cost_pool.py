"""CostPool (stock/costing.py): one product's stock at cost, weighted average. Plain examples, no database."""
import random
from types import SimpleNamespace

from app.routes.business.stock.costing import CostPool
from app.utils.money import next_slice_of_total, split_exactly


def move(kind, quantity, unit_cost=0, total_cost=None, day=1, number=1):
    return SimpleNamespace(kind=kind, quantity=quantity, unit_cost=unit_cost, total_cost=total_cost, occurred_on=day,
                           id=number)


def test_items_go_out_at_the_average_cost():
    pool = CostPool()
    pool.record_all([move("purchase", 10, 100), move("purchase", 10, 120)])
    sale = move("sale", -10)
    pool.record(sale)
    assert (sale.total_cost, sale.unit_cost) == (1100, 110)           # not 1,200 at the latest price
    assert (pool.items, pool.value) == (10, 1100)


def test_the_last_items_out_take_what_is_left():
    pool = CostPool().record_all([move("purchase", 3, 0, total_cost=1000)])
    sales = [move("sale", -1, number=n) for n in (2, 3, 4)]
    pool.record_all(sales)
    assert [s.total_cost for s in sales] == [333, 334, 333] and sum(s.total_cost for s in sales) == 1000
    assert (pool.items, pool.value) == (0, 0)


def test_a_sale_before_its_purchase_uses_the_last_known_cost():
    pool = CostPool(last_unit_cost=250)
    sale = move("sale", -2)
    pool.record(sale)
    assert sale.total_cost == 500 and pool.items == -2


def test_sending_back_what_emptied_the_pool_puts_what_is_left_on_the_latest_sale():
    """Bought 10 at 100 and 10 at 200, sold 10 at the average 150, sent the 200 ones back."""
    pool = CostPool().record_all([move("purchase", 10, 100), move("purchase", 10, 200)])
    sale = move("sale", -10)
    pool.record(sale)
    assert sale.total_cost == 1500
    pool.record(move("purchase_return", -10, 200, total_cost=2000))
    assert (pool.items, pool.value) == (0, 0)                          # never worth something with no items
    assert sale.total_cost == 1000 and sale.unit_cost == 100          # what really left with the sale


def test_stock_no_movement_explains_counts_as_opening_stock():
    product = SimpleNamespace(quantity=15, unit_cost=90)
    moves = [move("purchase", 10, 100)]
    pool = CostPool.before_history(product, moves)
    assert (pool.items, pool.value, pool.last_unit_cost) == (5, 500, 100)   # at the first purchase's cost
    assert CostPool.before_history(SimpleNamespace(quantity=0, unit_cost=90), []).last_unit_cost == 90


def test_everything_bought_is_either_sold_or_still_in_stock():
    """B = COGS + V + what went back, for any order of purchases, sales and returns."""
    rng = random.Random(7)
    for _ in range(500):
        pool, bought, sent_back, out = CostPool(), 0, 0, []
        for n in range(rng.randint(1, 30)):
            if rng.random() < 0.5 or pool.items <= 0:
                q, c = rng.randint(1, 40), rng.randint(1, 5000)
                pool.record(move("purchase", q, c, number=n))
                bought += q * c
            elif rng.random() < 0.2:
                q = rng.randint(1, pool.items)
                paid = next_slice_of_total(pool.value, 0, q, pool.items)
                pool.record(move("purchase_return", -q, total_cost=paid, number=n))
                sent_back += paid
            else:
                sale = move("sale", -rng.randint(1, pool.items), number=n)
                pool.record(sale)
                out.append(sale)
        assert bought == sum(s.total_cost for s in out) + pool.value + sent_back


def test_slices_of_a_total_add_up_exactly():
    assert [next_slice_of_total(1000, taken, 1, 3) for taken in range(3)] == [333, 334, 333]
    assert next_slice_of_total(1000, 0, 2, 3) + next_slice_of_total(1000, 2, 1, 3) == 1000
    assert split_exactly(1000, 3) == [333, 334, 333]
