from flask_wtf import FlaskForm
from datetime import date

from wtforms import DateField, EmailField, PasswordField, SelectField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, InputRequired, Length, NumberRange, Optional, ValidationError

from app.models import Business
from app.utils.forms import MoneyField
from app.utils.security import password_problems


def _fee_currency():
    from app.routes.platform.subscriptions import fee_currency

    return fee_currency()


def _strip(v):
    return v.strip() if isinstance(v, str) else v


class PlatformLoginForm(FlaskForm):
    email = EmailField("Email", filters=[_strip], validators=[DataRequired("Enter your email.")])
    password = PasswordField("Password", validators=[DataRequired("Enter your password.")])


class NewBusinessForm(FlaskForm):
    """A business and its first administrator, who then adds everyone else."""

    name = StringField("Business name", filters=[_strip], validators=[DataRequired("Enter the business name"), Length(min=2, max=120)])
    username = StringField("Business username", filters=[_strip, lambda v: v.lower() if isinstance(v, str) else v],
                           validators=[DataRequired("Enter a business username"), Length(max=30)])
    admin_name = StringField("Administrator's full name", filters=[_strip],
                             validators=[DataRequired("Enter their full name"), Length(max=120)])
    admin_email = EmailField("Administrator's email", filters=[_strip, lambda v: v.lower() if isinstance(v, str) else v],
                             validators=[DataRequired("Enter their email"), Email("Enter a valid email address"), Length(max=255)])
    # The administrator confirms it (or changes it, once) in Settings before recording anything
    currency = SelectField("Currency", validators=[DataRequired("Pick a currency")])

    def __init__(self, *args, **kwargs):
        from flask import current_app

        from app.routes.business.settings.forms import currency_choices

        super().__init__(*args, **kwargs)
        self.currency.choices = currency_choices()
        if not self.currency.data:
            self.currency.data = current_app.config.get("DEFAULT_CURRENCY", "RWF")

    def validate_username(self, field):
        problem = Business.username_problem(field.data)
        if problem:
            raise ValidationError(problem)
        if Business.query.filter_by(username=field.data).first():
            raise ValidationError(f"'{field.data}' is already taken")

    def validate_admin_name(self, field):
        if len(field.data.split()) < 2:
            raise ValidationError("Enter first and last name")


class PlatformPasswordForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired("Enter your current password.")])
    new_password = PasswordField("New password", validators=[DataRequired("Choose a new password.")])
    confirm_password = PasswordField("Confirm new password", validators=[
        DataRequired("Type the new password again."), EqualTo("new_password", "The two passwords don't match.")])

    def validate_new_password(self, field):
        problems = password_problems(field.data)
        if problems:
            raise ValidationError("Use " + ", ".join(problems) + ".")


class PaymentForm(FlaskForm):
    """A subscription payment received from a business (cash, mobile money …). Choices are set by the route."""

    business = SelectField("Business")          # the business username
    months = SelectField("Plan", coerce=int)
    start_month = SelectField("First month")
    # In the subscription currency, with cents ("7.50"); kept in cents
    amount = MoneyField("Amount received", currency=lambda: _fee_currency(),
                        validators=[InputRequired("Enter the amount received"), NumberRange(min=1, message="Enter the amount received")])
    paid_on = DateField("Paid on", default=date.today, validators=[DataRequired("Pick a date")])
    method = SelectField("How they paid")
    note = StringField("Note", filters=[_strip], validators=[Optional(), Length(max=200)])

    def validate_paid_on(self, field):
        if field.data and field.data > date.today():
            raise ValidationError("The date can't be in the future")


class DeleteBusinessForm(FlaskForm):
    """Delete a business for good. The platform administrator types its username and their own password."""

    confirm_username = StringField("Type the business username to confirm",
                                   filters=[_strip, lambda v: v.lower() if isinstance(v, str) else v],
                                   validators=[DataRequired("Type the business username")])
    password = PasswordField("Your platform password", validators=[DataRequired("Enter your password")])
