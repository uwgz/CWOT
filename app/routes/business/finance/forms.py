from datetime import date

from flask_wtf import FlaskForm
from wtforms import DateField, IntegerField, SelectField, StringField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional, Regexp, ValidationError

from app.models.business.finance import EXPENSE_CATEGORIES, INCOME_CATEGORIES
from app.models.business.payroll import period_key, period_label, shift_period
from app.utils.forms import MoneyField
from app.utils.timezones import business_today


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _not_future(form, field):
    if field.data and field.data > business_today():
        raise ValidationError("The date can't be in the future")


class MoneyForm(FlaskForm):
    """Record income or Record expense (same fields; created with prefix='income' or 'expense')."""

    amount = MoneyField("Amount", validators=[InputRequired("Enter an amount"), NumberRange(min=1, message="Enter an amount")])
    occurred_on = DateField("Date", default=date.today, validators=[DataRequired("Pick a date"), _not_future])
    category = SelectField("Category")
    party = StringField("Paid to / received from", filters=[_strip], validators=[Optional(), Length(max=120)])
    description = StringField("Description", filters=[_strip], validators=[DataRequired("Add a short description"), Length(max=200)])
    # Equipment only: its cost is spread over these months in profit (finance/depreciation.py)
    useful_months = IntegerField("Lasts about (months)", default=36,
                                 validators=[Optional(), NumberRange(min=1, max=600, message="Between 1 and 600 months")])
    # Any other expense paid ahead (rent for January–April): profit carries it month by month (depreciation.prepaid)
    covers_months = IntegerField("Covers (months)", validators=[
        Optional(), NumberRange(min=1, max=120, message="Between 1 and 120 months")])
    covers_from = StringField("First month it covers", filters=[_strip], render_kw={"type": "month"},
                              validators=[Optional(), Regexp(r"^\d{4}-(0[1-9]|1[0-2])$", message="Pick a month")])


def money_form(kind, fresh=False):
    form = MoneyForm(formdata=None, prefix=kind) if fresh else MoneyForm(prefix=kind)
    form.category.choices = INCOME_CATEGORIES if kind == "income" else EXPENSE_CATEGORIES
    if fresh:
        form.category.data = "Service fees" if kind == "income" else "Rent & utilities"
    return form


def money_edit_form(fresh=False):
    """Edit an income or expense (administrators). Both lists of categories; the route checks the right one."""
    form = MoneyForm(formdata=None, prefix="edit") if fresh else MoneyForm(prefix="edit")
    form.category.choices = list(dict.fromkeys(INCOME_CATEGORIES + EXPENSE_CATEGORIES))
    return form


class SalaryEditForm(FlaskForm):
    """Fix a salary payment: date or bonus. The salary itself can't be changed."""

    paid_on = DateField("Date paid", validators=[DataRequired("Pick a date"), _not_future])
    bonus = MoneyField("Bonus", default=0, validators=[Optional(), NumberRange(min=0, message="Can't be negative")])


class SalaryForm(FlaskForm):
    employee_id = SelectField("Team member", coerce=int)
    period = SelectField("Month")
    paid_on = DateField("Date paid", default=date.today, validators=[DataRequired("Pick a date"), _not_future])
    # all of the month's salary or a part; anything above it is a bonus
    amount = MoneyField("Salary paid now", validators=[Optional(), NumberRange(min=0, message="Can't be negative")])
    bonus = MoneyField("Bonus", default=0, validators=[Optional(), NumberRange(min=0, message="Can't be negative")])


def salary_form(employees, fresh=False):
    form = SalaryForm(formdata=None) if fresh else SalaryForm()
    form.employee_id.choices = [(e.id, f"{e.full_name} — {e.job_title}") for e in employees]
    this = period_key(business_today())
    form.period.choices = [(key, period_label(key)) for key in (this, shift_period(this, -1), shift_period(this, 1))]
    if fresh:
        form.period.data = this
    return form


class CashForm(FlaskForm):
    """Cash position for the "How much loss can we afford?" card."""

    cash_on_hand = MoneyField("Cash on hand today", validators=[
        InputRequired("Enter the total of your bank, mobile money and cash"), NumberRange(min=0, message="Can't be negative")])
    debts = MoneyField("Money the business owes", default=0, validators=[
        Optional(), NumberRange(min=0, message="Can't be negative")])
    reserve_months = IntegerField("Safety reserve (months of running costs)", default=3, validators=[
        InputRequired("Enter a number of months"), NumberRange(min=0, max=24, message="Between 0 and 24 months")])
    target_months = IntegerField("Months to become profitable", default=12, validators=[
        InputRequired("Enter a number of months"), NumberRange(min=1, max=60, message="Between 1 and 60 months")])
