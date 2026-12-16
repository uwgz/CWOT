from flask_wtf import FlaskForm
from wtforms import BooleanField, SelectField, StringField
from wtforms.validators import DataRequired, Email, Length, Optional

from config import BUSINESS_CURRENCIES


def currency_choices():
    return [(code, f"{code} — {name}") for code, name in BUSINESS_CURRENCIES.items()]


class CurrencyForm(FlaskForm):
    """Confirm the currency the platform picked, or change it — once."""

    currency = SelectField("Currency", validators=[DataRequired("Pick a currency")])
    understood = BooleanField("I understand the currency can't be changed after this.",
                              validators=[DataRequired("Tick the box to confirm.")])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.currency.choices = currency_choices()        # set here, like the other forms (no wtforms warning)


class DetailsForm(FlaskForm):
    """Contact details printed at the top of every report (managers and administrators)."""

    contact_phone = StringField("Phone", filters=[lambda v: (v or "").strip()], validators=[Optional(), Length(max=40)])
    contact_email = StringField("Email", filters=[lambda v: (v or "").strip()],
                                validators=[Optional(), Email("Enter a valid email address"), Length(max=255)])
    contact_address = StringField("Address", filters=[lambda v: (v or "").strip()], validators=[Optional(), Length(max=255)])
    tax_id = StringField("Tax number (TIN)", filters=[lambda v: (v or "").strip()], validators=[Optional(), Length(max=40)])
