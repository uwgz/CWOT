from flask_wtf import FlaskForm
from wtforms import BooleanField, StringField
from wtforms.validators import AnyOf, InputRequired

from app.models.personal.finance import LoanDirection
from app.utils.currency import RATES
from app.utils.forms import Amount, Day, Number, WholeNumber, strip

CHECK = "Loan not saved. Check the person, direction, currency and amount."
RATE = "Loan not saved. Enter an interest rate of 0 or more."
DATES = "Loan not saved. Enter a start date and a due date."
ACCOUNT = "Loan not saved. Choose one of your accounts."
REPAY = "Check the date and amount of the repayment."


class LoanForm(FlaskForm):
    """New loan. Every field is required."""

    person = StringField("Person", filters=[lambda v: strip(v)[:120] if isinstance(v, str) else v],
                         validators=[InputRequired(CHECK)])
    direction = StringField("Direction", validators=[AnyOf(LoanDirection.values(), message=CHECK)])
    currency = StringField("Currency", validators=[AnyOf(list(RATES), message=CHECK)])
    principal = Number("Amount", invalid=CHECK,
                       validators=[InputRequired(CHECK), Amount(CHECK, positive=True, allow_zero=False)])
    rate = Number("Interest rate", invalid=RATE, validators=[InputRequired(RATE), Amount(RATE, positive=True)])
    start_date = Day("Start date", invalid=DATES, validators=[InputRequired(DATES)])
    due_date = Day("Due date", invalid=DATES, validators=[InputRequired(DATES)])
    account_id = WholeNumber("Account", invalid=ACCOUNT, validators=[InputRequired(ACCOUNT)])

    def values(self):
        return {name: self[name].data for name in ("person", "direction", "currency", "principal", "rate",
                                                   "start_date", "due_date", "account_id")}


class RepayForm(FlaskForm):
    account_id = WholeNumber("Account", invalid="Choose one of your accounts.",
                             validators=[InputRequired("Choose one of your accounts.")])
    date = Day("Date", invalid=REPAY, validators=[InputRequired(REPAY)])
    amount = Number("Amount", invalid=REPAY,
                    validators=[InputRequired(REPAY), Amount(REPAY, positive=True, allow_zero=False)])
    close = BooleanField("Close the loan with this payment")       # even if less than what is left
