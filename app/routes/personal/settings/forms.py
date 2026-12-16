from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional

from app.utils.forms import Number, lower, strip


class CurrencyForm(FlaskForm):
    base = StringField("Base currency")


class FlagsForm(FlaskForm):
    """The four flag settings (see FLAG_FIELDS in transactions/services.py); reset=1 puts the defaults back."""

    mean_factor = Number(invalid="Unusual size must be a number.", validators=[Optional()])
    month_share = Number(invalid="Share of a month must be a number.", validators=[Optional()])
    pace_share = Number(invalid="Goal: saving pace must be a number.", validators=[Optional()])
    gap_share = Number(invalid="Goal: what is left must be a number.", validators=[Optional()])
    reset = StringField()

    def values(self):
        return {name: self[name].data for name in ("mean_factor", "month_share", "pace_share", "gap_share")}


class NameForm(FlaskForm):
    name = StringField("Name", filters=[strip], validators=[
        DataRequired("Enter a name of 1 to 120 characters."),
        Length(max=120, message="Enter a name of 1 to 120 characters.")])


class HeirForm(FlaskForm):
    heir_email = StringField("Heir's email", filters=[lower], validators=[
        DataRequired("Enter a valid email for your heir."),
        Email("Enter a valid email for your heir."),
        Length(max=255, message="Enter a valid email for your heir.")])
    heir_dial = StringField("Country code", filters=[strip])
    heir_phone = StringField("Phone")


class PasswordForm(FlaskForm):
    current = PasswordField("Current password")
    new = PasswordField("New password", validators=[
        Length(min=8, max=128, message="Use a new password of 8 to 128 characters.")])
    confirm = PasswordField("Confirm", validators=[EqualTo("new", "The two new passwords do not match.")])


class EmailForm(FlaskForm):
    email = StringField("New email", filters=[lower], validators=[
        DataRequired("Enter a valid email address."),
        Email("Enter a valid email address."),
        Length(max=255, message="Enter a valid email address.")])
    password = PasswordField("Password")


class DeleteForm(FlaskForm):
    password = PasswordField("Password")
    confirm = StringField("Type DELETE")
