from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import InputRequired

from app.utils.forms import Amount, Number

POSITIVE = "Goal must be a positive number."


class GoalForm(FlaskForm):
    amount = Number("Goal", invalid=POSITIVE,
                    validators=[InputRequired(POSITIVE), Amount(POSITIVE, positive=True, allow_zero=False)])


class GoalModeForm(FlaskForm):
    cash_only = StringField()    # "1": account balances only; anything else: net worth
