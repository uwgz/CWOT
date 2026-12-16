"""The one rounding rule of the app (app/utils/money.py): every division of money rounds half up in whole smallest
units, parts always add up to the whole, and Money never mixes currencies."""
import random

import pytest

from app.utils.money import (Money, divide_rounding_half_up, percentage_of, round_to_cents, round_to_whole_units,
                             share_of_total, split_exactly)


def test_dividing_money_rounds_half_up_in_whole_units():
    assert divide_rounding_half_up(35_800, 192) == 186           # cost of one loaf
    assert divide_rounding_half_up(5, 2) == 3 and divide_rounding_half_up(7, 2) == 4   # halves go up (not to even)
    assert divide_rounding_half_up(1_000, 0) == 0                 # nothing to divide by


def test_shares_and_splits_add_up_to_the_whole_exactly():
    assert share_of_total(1_000, 2, 3) == 667
    assert split_exactly(1_000, 3) == [333, 334, 333]
    for _ in range(2_000):
        total, count = random.randint(0, 10**9), random.randint(1, 50)
        assert sum(split_exactly(total, count)) == total


def test_computed_numbers_round_like_people_expect():
    assert round_to_whole_units(2.5) == 3 and round_to_whole_units(-2.5) == -3      # round() gives 2 and -2
    assert round_to_cents(2.675) == 2.68 and round_to_cents(1.005) == 1.01          # round(x, 2) gives 2.67, 1.0
    assert percentage_of(1, 3) == 33.3 and percentage_of(5, 0) is None


def test_money_keeps_its_currency_and_its_rules():
    price = Money.from_text("12.50", "USD")
    assert price.minor == 1_250 and (price * 3).minor == 3_750 and price.divided_by(4).minor == 313
    assert [p.minor for p in Money(1_000, "RWF").split_exactly(3)] == [333, 334, 333]
    assert str(Money(125_050, "USD")) == "1,250.50 USD" and str(Money(46_000, "RWF")) == "46,000 RWF"
    with pytest.raises(ValueError):
        price + Money(100, "RWF")                                  # never mixed, never silently converted
    with pytest.raises(AttributeError):
        price.minor = 5                                            # an amount doesn't change: make a new one
