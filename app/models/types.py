"""Column types shared by the models."""
from decimal import ROUND_HALF_UP, Decimal

from app.extensions import db


class Cents(db.TypeDecorator):
    """CountWell Personal money stored as whole cents (BIGINT), read in Python as an amount (1250.5). Rounded to the
    cent, half up, on the way in, so 0.1 + 0.2 is stored as 30 cents."""

    impl = db.BigInteger
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return int((Decimal(str(value)) * 100).to_integral_value(ROUND_HALF_UP))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return float(Decimal(int(round(value))) / 100)

    def coerce_compared_value(self, op, value):
        return self                       # amount > 0, amount < 1000: the number is turned into cents too
