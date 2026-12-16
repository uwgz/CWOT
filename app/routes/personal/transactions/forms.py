from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import InputRequired, Optional

from app.routes.personal.transactions.services import MISSING_FIELDS_MESSAGE, TX_MESSAGE
from app.utils.forms import Amount, Day, Number, WholeNumber, strip


def _cut(n):
    return lambda v: strip(v)[:n] if isinstance(v, str) else v


class TransactionForm(FlaskForm):
    """Add transaction / Edit transaction. kind is only used when adding (an edit keeps the kind)."""

    kind = StringField("Type")
    account_id = WholeNumber("Account", invalid=TX_MESSAGE, validators=[InputRequired(TX_MESSAGE)])
    to_account_id = WholeNumber("To account", invalid=TX_MESSAGE, validators=[Optional()])
    amount = Number("Amount", invalid=TX_MESSAGE, validators=[InputRequired(TX_MESSAGE), Amount(TX_MESSAGE)])
    received = Number("Amount received", invalid=TX_MESSAGE, validators=[Optional(), Amount(TX_MESSAGE)])
    date = Day("Date", invalid=TX_MESSAGE, validators=[InputRequired(TX_MESSAGE)])
    category = StringField("Category", filters=[_cut(120)], validators=[InputRequired(MISSING_FIELDS_MESSAGE)])
    note = StringField("Description", filters=[_cut(255)], validators=[InputRequired(MISSING_FIELDS_MESSAGE)])

    def values(self):
        return dict(account_id=self.account_id.data, to_account_id=self.to_account_id.data, amount=self.amount.data,
                    received=self.received.data, on=self.date.data, category=self.category.data, note=self.note.data)


class RepeatForm(FlaskForm):
    frequency = StringField("How often")
