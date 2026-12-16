from datetime import date

from flask_wtf import FlaskForm
from wtforms import DateField, SelectField, StringField
from wtforms.validators import DataRequired, Email, InputRequired, Length, NumberRange, Regexp, ValidationError

from app.utils.forms import MoneyField
from app.utils.phone import format_phone, phone_problem


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class EmployeeForm(FlaskForm):
    """Add employee. The username and temporary password are created by the server."""

    first_name = StringField("First name", filters=[_strip], validators=[DataRequired("Required"), Length(max=60)])
    last_name = StringField("Last name", filters=[_strip], validators=[DataRequired("Required"), Length(max=60)])
    # Email is required: it's how the person is identified and contacted
    email = StringField("Email", filters=[_strip, lambda v: v.lower() if isinstance(v, str) else v],
                        validators=[DataRequired("Enter their email address"), Email("Enter a valid email address"), Length(max=255)])
    phone = StringField("Phone", filters=[_strip], validators=[Length(max=40)])
    job_title = StringField("Job title", filters=[_strip], validators=[DataRequired("Required"), Length(max=80)])
    start_date = DateField("Start date", default=date.today, validators=[DataRequired("Pick a start date")])
    salary = MoneyField("Monthly salary", validators=[InputRequired("Enter the monthly salary"), NumberRange(min=0, message="Salary can't be negative")])
    access = SelectField("Access level")  # choices set per request (you can't grant more than you have)

    def validate_phone(self, field):
        problem = phone_problem(field.data)
        if problem:
            raise ValidationError(problem)
        field.data = format_phone(field.data)   # saved as +250 788 123 456


class UsernameForm(FlaskForm):
    username = StringField(
        "Username",
        filters=[lambda v: (v or "").strip().lower()],
        validators=[DataRequired("Enter a username"),
                    Regexp(r"^[a-z0-9._-]{3,64}$", message="3–64 characters: letters, numbers, dot, dash or underscore")],
    )
