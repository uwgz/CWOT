"""Property (Stock › Property): rental items (chairs, tents, a car …) and business equipment (a computer, a fridge …).
Buying one is a Finance entry of kind "property", spread over its useful life (finance/depreciation.py).

    source="rental", source_id=item.id            rent received and the item's expenses
    source="rental_purchase", source_id=item.id   buying the item
Break-even: rent minus expenses reaches its cost."""

from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin
from app.utils.timezones import business_today

KINDS = {"rental": "Rental property", "equipment": "Business equipment"}

# how the rate is charged: value -> (one, many)
RATE_UNITS = {"hour": ("hour", "hours"), "day": ("day", "days"), "month": ("month", "months"), "fixed": ("rental", "rentals")}


class RentalItem(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "rental_items"
    __table_args__ = (db.UniqueConstraint("business_id", "name", name="uq_rental_item_name"),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), default="rental")                   # rental | equipment (KINDS); empty: rental
    name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)       # how many you own (200 chairs, 1 car)
    rate = db.Column(db.BigInteger, nullable=False, default=0)        # per unit per hour/day/month, or per rental
    rate_unit = db.Column(db.String(8), nullable=False, default="day")
    cost = db.Column(db.BigInteger, nullable=False, default=0)        # what all of them cost you: the money to win back
    acquired_on = db.Column(db.Date, nullable=False, default=lambda: business_today())
    note = db.Column(db.String(200))
    is_active = db.Column(db.Boolean, nullable=False, default=True)    # False: not rented out any more (kept with its history)
    breakeven_on = db.Column(db.Date)                                  # the day it had paid for itself
    useful_months = db.Column(db.Integer)                              # how long it lasts: its cost is spread over it

    @property
    def is_equipment(self):
        return self.kind == "equipment"

    @property
    def kind_label(self):
        return KINDS["equipment" if self.is_equipment else "rental"]

    @property
    def unit_words(self):
        return RATE_UNITS.get(self.rate_unit, ("day", "days"))

    @property
    def rate_label(self):
        """'per chair per day' style wording, without the amount."""
        per_unit = f"per item per {self.unit_words[0]}" if self.quantity > 1 else f"per {self.unit_words[0]}"
        return "per rental" if self.rate_unit == "fixed" else per_unit
