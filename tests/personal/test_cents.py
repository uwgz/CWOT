"""CountWell Personal amounts are stored as whole cents (models/types.py): no binary fractions in the database."""
from sqlalchemy import text

from app.extensions import db
from app.models import PersonalAccount, PersonalTransaction
from app.models.personal.finance import TransactionType
from app.routes.personal.accounts.services import get_accounts
from tests.personal.test_pages import person  # noqa: F401  (fixture)


def test_amounts_are_whole_cents(app, person):  # noqa: F811
    acct = PersonalAccount.query.filter_by(user_id=person.id).first()
    acct.opening = 0.1
    for amount in (0.1, 0.2, -0.05):
        db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, amount=amount,
                                           type=TransactionType.INCOME if amount > 0 else TransactionType.EXPENSE,
                                           note="test"))
    db.session.commit()
    raw = sorted(v for (v,) in db.session.execute(text("SELECT amount FROM personal_transactions")))
    assert raw == [-5, 10, 20]                                   # cents in the table
    assert db.session.get(PersonalAccount, acct.id).opening == 0.1
    balance = next(a for a in get_accounts(person) if a["id"] == acct.id)["balance"]
    assert balance == 0.35                                       # 0.1 + 0.1 + 0.2 − 0.05, exactly
    assert PersonalTransaction.query.filter(PersonalTransaction.amount > 0.15).count() == 1   # compared in cents too
