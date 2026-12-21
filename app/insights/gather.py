"""AI suggests: one person's numbers, read for app/insights/personal.py. Only their rows, in their base currency;
transfers between their own accounts and loan cash are left out."""
from datetime import timedelta

from app.extensions import db
from app.insights.personal import Goal, Loan, PersonalData, Txn
from app.models import PersonalAccount as Account, PersonalLoan as LoanRow, PersonalTransaction as Transaction
from app.models.personal.finance import LoanDirection, LoanStatus, TransactionType
from app.utils.currency import base_of, to_base
from app.utils.timezones import local_today

HISTORY_DAYS = 365


def personal_data(user, today=None):
    from app.routes.personal.dashboard.services import summary
    from app.routes.personal.goals.services import active_goal

    today = today or local_today()
    rows = (db.session.query(Transaction.date, Transaction.amount, Transaction.category, Transaction.is_recurring,
                             Transaction.recur_freq, Account.currency)
            .join(Account, Account.id == Transaction.account_id)
            .filter(Transaction.user_id == user.id, Transaction.transfer_id.is_(None),
                    Transaction.type != TransactionType.LOAN,
                    Transaction.date > today - timedelta(days=HISTORY_DAYS), Transaction.date <= today).all())
    txns = [Txn(d, to_base(amount, cur), category or "", freq.value if recurring and freq else "")
            for d, amount, category, recurring, freq, cur in rows]

    loans = [Loan(l.person, l.direction == LoanDirection.BORROWED, to_base(l.left, l.currency), l.rate or 0,
                  l.start_date, l.due_date)
             for l in LoanRow.query.filter(LoanRow.user_id == user.id, LoanRow.status != LoanStatus.SETTLED)]

    s = summary(user)
    g = active_goal(user)
    goal = Goal(g.amount, s["progress"], bool(g.cash_only), g.target_date) if g else None
    return PersonalData(today=today, base=base_of(user), txns=txns, liquid=s["liquid"], credit_owed=s["owed"],
                        loans=loans, goal=goal)
