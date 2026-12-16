from datetime import date

from flask_wtf import FlaskForm
from wtforms import DateField, DecimalField, HiddenField, IntegerField, RadioField, SelectField, StringField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional

from app.utils.forms import MoneyField


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class ItemForm(FlaskForm):
    """Stock › Property: add rental property or business equipment, or change it (item_id set)."""

    item_id = HiddenField()
    kind = RadioField("What is it?", default="rental",
                      choices=[("rental", "Rental property"), ("equipment", "Business equipment")])
    name = StringField("Name", filters=[_strip], validators=[DataRequired("Name it, e.g. Laptop, Plastic chairs"), Length(max=120)])
    quantity = IntegerField("How many you own", default=1, validators=[InputRequired("How many?"), NumberRange(min=1, message="At least 1")])
    rate = MoneyField("Rent", validators=[Optional(), NumberRange(min=0, message="Can't be negative")])
    rate_unit = SelectField("Charged", default="day")
    cost = MoneyField("What it cost you", default=0, validators=[Optional(), NumberRange(min=0, message="Can't be negative")])
    acquired_on = DateField("Bought on", default=date.today, validators=[DataRequired("Pick a date")])
    useful_years = DecimalField("How many years it will be used", default=3, places=1,     # empty: 3 years
                                validators=[Optional(), NumberRange(min=0.1, max=50, message="Between 0.1 and 50 years")])
    note = StringField("Note", filters=[_strip], validators=[DataRequired("Add a short note, e.g. White plastic, from Kigali Market"),
                                                             Length(max=200)])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rate_unit.choices = [("hour", "per hour"), ("day", "per day"), ("month", "per month"),
                                  ("fixed", "fixed price per rental")]

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators)
        if self.kind.data == "rental" and self.rate.data is None:
            self.rate.errors = list(self.rate.errors) + ["Enter the rent"]
            ok = False
        return ok

    @property
    def useful_months(self):
        return max(1, round(float(self.useful_years.data or 3) * 12))


class RentalMoneyForm(FlaskForm):
    """Finance: money for a rental item — rent received (income) or money spent on it (expense)."""

    item_id = SelectField("Item", validators=[DataRequired("Choose the item.")])
    kind = SelectField("Income or expense", default="income")
    amount = MoneyField("Amount", validators=[InputRequired("Enter the amount"), NumberRange(min=1, message="Enter the amount")])
    category = SelectField("Category", default="Repairs & maintenance")
    occurred_on = DateField("Date", default=date.today, validators=[DataRequired("Pick a date")])
    note = StringField("Note", filters=[_strip], validators=[DataRequired("Add a short note, e.g. 50 chairs × 2 days"), Length(max=120)])

    def __init__(self, *args, items=(), **kwargs):
        from app.routes.business.rentals.services import EXPENSE_CHOICES

        super().__init__(*args, **kwargs)
        self.item_id.choices = [("", "Choose…")] + [(str(i.id), i.name) for i in items]
        self.kind.choices = [("income", "Income — rent received"), ("expense", "Expense — money spent on it")]
        self.category.choices = [(c, c) for c in EXPENSE_CHOICES]
