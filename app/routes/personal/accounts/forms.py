from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import AnyOf, InputRequired, Regexp

from app.models.personal.finance import AccountType
from app.utils.currency import RATES
from app.utils.forms import Amount, Number, strip

CHECK = "Check the account name, last four digits, type and currency."


class AccountForm(FlaskForm):
    """Add account / Edit account. Every field is required."""

    name = StringField("Name", filters=[lambda v: strip(v)[:120] if isinstance(v, str) else v],
                       validators=[InputRequired(CHECK)])
    last_four = StringField("Last four digits", filters=[strip],
                            validators=[InputRequired(CHECK), Regexp(r"^\d{4}$", message=CHECK)])
    type = StringField("Type", validators=[AnyOf(AccountType.values(), message=CHECK)])
    currency = StringField("Currency", validators=[AnyOf(list(RATES), message=CHECK)])
    balance = Number("Balance", invalid="Balance must be a number.",
                     validators=[InputRequired("Balance must be a number."), Amount("Balance must be a number.")])

    def values(self):
        return dict(name=self.name.data, last_four=self.last_four.data, kind=self.type.data,
                    currency=self.currency.data, opening=self.balance.data)
