from flask_wtf import FlaskForm
from wtforms import DateField, StringField
from wtforms.validators import InputRequired

from app.utils.forms import Amount, Number

POSITIVE = "Goal must be a positive number."


class GoalForm(FlaskForm):
    amount = Number("Goal", invalid=POSITIVE,
                    validators=[InputRequired(POSITIVE), Amount(POSITIVE, positive=True, allow_zero=False)])
    # every goal has a date: the plan works out what to put aside each month to get there
    target_date = DateField("By", validators=[InputRequired("Choose the date you want to reach it by.")])


class GoalModeForm(FlaskForm):
    cash_only = StringField()    # "1": account balances only; anything else: net worth
