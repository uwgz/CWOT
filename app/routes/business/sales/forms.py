from datetime import date

from flask_wtf import FlaskForm
from wtforms import DateField, HiddenField, StringField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional, ValidationError

from app.utils.forms import MoneyField
from app.utils.timezones import business_today


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class SaleForm(FlaskForm):
    """The top of an order. The item rows are read separately (app.routes.business.sales.services.parse_lines)."""

    partner_id = HiddenField()          # empty = walk-in customer
    # a known customer: what they pay now (empty = all of it); the rest within Settings → Known customers
    paid_now = MoneyField("Paid now", validators=[Optional(), NumberRange(min=0, message="Enter what they paid now")])
    sold_on = DateField("Date", default=date.today, validators=[DataRequired("Pick a date")])
    notes = StringField("Notes", filters=[_strip], validators=[DataRequired("Add a note, e.g. MoMo, call before coming"), Length(max=255)])
    deliver_to = StringField("Deliver to", filters=[_strip], validators=[Optional(), Length(max=200)])

    def validate_sold_on(self, field):
        if field.data and field.data > business_today():
            raise ValidationError("The date can't be in the future")


class PaymentForm(FlaskForm):
    """A customer pays what was left pending on a sale."""

    amount = MoneyField("Amount received", validators=[InputRequired("Enter the amount"), NumberRange(min=1, message="Enter the amount")])
    paid_on = DateField("Date", default=date.today, validators=[DataRequired("Pick a date")])
    note = StringField("Note", filters=[_strip], validators=[Optional(), Length(max=80)])
