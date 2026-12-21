
from flask_wtf import FlaskForm
from wtforms import DateField, DecimalField, HiddenField, IntegerField, StringField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional, ValidationError

from app.utils.forms import MoneyField
from app.utils.timezones import business_today


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _not_future(form, field):
    if field.data and field.data > business_today():
        raise ValidationError("The date can't be in the future")


class BuyStockForm(FlaskForm):
    """Refill an existing product (picked by search) or add a new one. Always recorded as an expense."""

    mode = HiddenField(default="refill")              # refill | new
    product_id = HiddenField()                        # set by the search box
    name = StringField("Product name", filters=[_strip], validators=[Optional(), Length(max=120)])
    quantity = IntegerField("Quantity", default=1, validators=[InputRequired("Enter a quantity"), NumberRange(min=1, message="Enter a quantity")])
    unit_cost = MoneyField("Cost per item", validators=[InputRequired("Enter the cost"), NumberRange(min=1, message="Enter the cost")])
    purchased_on = DateField("Date", default=lambda: business_today(), validators=[DataRequired("Pick a date"), _not_future])
    notes = StringField("Notes", filters=[_strip], validators=[DataRequired("Add a note, e.g. supplier or how it was paid"), Length(max=200)])

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators)
        if self.mode.data not in ("refill", "new"):
            self.mode.data = "refill"
        if self.mode.data == "new" and not self.name.data:
            self.name.errors = list(self.name.errors) + ["Enter a product name"]
            ok = False
        if self.mode.data == "refill" and not (self.product_id.data or "").isdigit():
            self.product_id.errors = list(self.product_id.errors) + ["Search and pick a product"]
            ok = False
        return ok


def _pct(label):
    return DecimalField(label, places=1, validators=[Optional(), NumberRange(min=0, max=1000, message="Between 0 and 1000")])


class PriceForm(FlaskForm):
    """The selling price — typed, or taken from the calculator above it (transport, expenses and keep %).
    The percentages are only remembered for next time; the price saved is what's in the price box."""

    selling_price = MoneyField("Selling price", validators=[InputRequired("Enter a price"), NumberRange(min=0, message="Can't be negative")])
    transport_pct = _pct("Transport %")
    expenses_pct = _pct("Expenses %")
    keep_pct = _pct("You keep %")


class MinimumForm(FlaskForm):
    min_level = IntegerField("Minimum level", validators=[InputRequired("Enter a number"), NumberRange(min=0, message="Can't be negative")])


class PurchaseEditForm(FlaskForm):
    """Edit a stock purchase (administrators)."""

    quantity = IntegerField("Quantity", validators=[InputRequired("Enter a quantity"), NumberRange(min=1, message="Enter a quantity")])
    unit_cost = MoneyField("Cost per item", validators=[InputRequired("Enter the cost"), NumberRange(min=1, message="Enter the cost")])
    occurred_on = DateField("Date", validators=[DataRequired("Pick a date"), _not_future])
    note = StringField("Notes", filters=[_strip], validators=[DataRequired("Add a note, e.g. supplier or how it was paid"), Length(max=200)])


class LocationForm(FlaskForm):
    """Add a location, or rename one (location_id set)."""

    location_id = HiddenField()
    name = StringField("Location name", filters=[_strip],
                       validators=[DataRequired("Give the location a name, e.g. Shelf A"), Length(max=60)])


class MoveForm(FlaskForm):
    """Move stock from one location to another. to_location is a location id, or "new" with new_location typed."""

    product_id = HiddenField()
    from_location = HiddenField()
    to_location = HiddenField()
    new_location = StringField("New location", filters=[_strip], validators=[Optional(), Length(max=60)])
    quantity = IntegerField("Quantity to move", validators=[InputRequired("Enter how many"), NumberRange(min=1, message="Move at least 1")])

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators)
        if not (self.product_id.data or "").isdigit():
            self.product_id.errors = list(self.product_id.errors) + ["Pick a product"]
            ok = False
        if not (self.from_location.data or "").isdigit():
            self.from_location.errors = list(self.from_location.errors) + ["Pick where it is now"]
            ok = False
        if self.to_location.data == "new":
            if not self.new_location.data:
                self.new_location.errors = list(self.new_location.errors) + ["Name the new location"]
                ok = False
        elif not (self.to_location.data or "").isdigit():
            self.to_location.errors = list(self.to_location.errors) + ["Pick where it goes"]
            ok = False
        return ok
