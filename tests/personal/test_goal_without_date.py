"""A goal saved before dates were required (target_date empty) must not break any page."""
from app.extensions import db
from app.models import PersonalGoal
from tests.personal.test_pages import person, signed_in, cash  # noqa: F401


def test_pages_with_an_old_goal_without_a_date(client, person, signed_in):
    from datetime import date, timedelta
    from app.models import PersonalTransaction
    from app.models.personal.finance import TransactionType
    acct = cash(person)
    for back in (5, 40, 70):
        d = date.today() - timedelta(days=back)
        db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=d, amount=2000, type=TransactionType.INCOME, category="Salary", note="Pay"))
        db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=d, amount=-1500, type=TransactionType.EXPENSE, category="Food & Dining", note="Food"))
    db.session.add(PersonalGoal(user_id=person.id, amount=500000))
    db.session.commit()
    for page in ("dashboard", "goals", "ai", "accounts", "transactions", "settings"):
        res = client.get(signed_in(f"/private/{page}"))
        assert res.status_code in (200, 302), page
