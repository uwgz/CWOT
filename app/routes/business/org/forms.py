from flask_wtf import FlaskForm
from wtforms import SelectField, StringField
from wtforms.validators import DataRequired, Email, Length, Optional

from app.models import Partner


def _strip(value):
    return " ".join(value.split()) if isinstance(value, str) else value


class PartnerForm(FlaskForm):
    name = StringField("Name", filters=[_strip], validators=[DataRequired("Enter the partner's name"), Length(max=120)])
    kind = SelectField("Type", choices=list(Partner.TYPES), default="Supplier")
    phone = StringField("Phone", filters=[_strip], validators=[Length(max=40)])
    email = StringField("Email", filters=[_strip], validators=[Optional(), Email("Check the email address"), Length(max=120)])
    address = StringField("Address", filters=[_strip], validators=[Length(max=200)])
    note = StringField("Notes", filters=[_strip], validators=[Length(max=200)])
