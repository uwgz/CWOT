"""Account rules: every person has a "Cash in hand" account; others have a name, type, currency and the last
four digits of their number. Balances are the opening balance plus every transaction."""
import secrets

from sqlalchemy import func

from app.extensions import db
from app.models import PersonalAccount as Account, PersonalTransaction as Transaction
from app.models.personal.finance import OTHER_EXPENSE, OTHER_INCOME, AccountType, TransactionType
from app.utils.currency import base_of, to_base
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)
from app.utils.timezones import personal_today

CASH_ACCOUNT_NAME = "Cash in hand"


class AccountError(ValueError):
    pass


def make_account_number(last_four, total_length=12):
    """Random digits ending in the real last four (only the last four are ever shown)."""
    return "".join(secrets.choice("0123456789") for _ in range(total_length - len(last_four))) + last_four


def free_last_four(user_id):
    """Four digits for an account the app makes (a business stake), different from every other account of this
    person and never 0000, which is Cash in hand's. Only the last four are ever shown, so they must tell accounts apart."""
    taken = {str(n or "")[-4:] for (n,) in db.session.query(Account.last_four).filter(Account.user_id == user_id)}
    for _ in range(50):
        four = "".join(secrets.choice("0123456789") for _ in range(4))
        if four != "0000" and four not in taken:
            return four
    return next(f"{n:04d}" for n in range(1, 10000) if f"{n:04d}" not in taken)


def create_default_account(user):
    """Every new person starts with a "Cash in hand" account in their base currency, so there is always
    somewhere to record a transaction or a loan. The caller commits."""
    acct = Account(user_id=user.id, name=CASH_ACCOUNT_NAME, type=AccountType.CASH, currency=base_of(user),
                   opening=0.0, last_four=make_account_number("0000"))
    db.session.add(acct)
    return acct


def get_accounts(user):
    """[{id, name, last_four, type, currency, opening, balance, base}] oldest first; base = balance in the base currency.
    The balance is today's: a transaction dated later (scheduled) counts once its day has come."""

    total = func.coalesce(func.sum(Transaction.amount), 0)
    rows = (db.session.query(Account, total)
            .outerjoin(Transaction, (Transaction.account_id == Account.id) & (Transaction.date <= personal_today(user)))
            .filter(Account.user_id == user.id)
            .group_by(Account.id).order_by(Account.id).all())
    out = []
    for a, t in rows:
        bal = a.opening + t
        out.append(dict(id=a.id, name=a.name, last_four=str(a.last_four), type=a.type.value, currency=a.currency,
                        opening=a.opening, balance=round_to_cents(bal), base=to_base(bal, a.currency)))
    return out


def _last_four_taken(user, digits, exclude_id=None):
    q = db.session.query(Account.id).filter(Account.user_id == user.id, Account.last_four.endswith(digits))
    if exclude_id is not None:
        q = q.filter(Account.id != exclude_id)
    return q.first() is not None


def _clean(kind, opening):
    kind = AccountType(kind)
    if kind is AccountType.CREDIT:
        opening = -abs(opening)  # what you owe is stored as a negative balance
    return kind, opening


def create_account(user, *, name, last_four, kind, currency, opening):
    if _last_four_taken(user, last_four):
        raise AccountError("Those last four digits are already used by another account.")
    kind, opening = _clean(kind, opening)
    db.session.add(Account(user_id=user.id, name=name, type=kind, currency=currency, opening=opening,
                           last_four=make_account_number(last_four)))
    db.session.commit()


def update_account(user, acct, *, name, last_four, kind, currency, opening):
    if _last_four_taken(user, last_four, exclude_id=acct.id):
        raise AccountError("Those last four digits are already used by another account.")
    if currency != acct.currency and Transaction.query.filter_by(account_id=acct.id).first() is not None:
        # the amounts of existing transactions would silently change meaning
        raise AccountError("The currency cannot be changed once an account has transactions.")
    kind, opening = _clean(kind, opening)
    if not acct.last_four.endswith(last_four):   # keep the number unless the digits changed
        acct.last_four = make_account_number(last_four)
    acct.name, acct.type, acct.currency, acct.opening = name, kind, currency, opening
    db.session.commit()


def delete_account(user, acct):
    """Remove an account and its transactions. The other side of a transfer becomes plain income or expense,
    so the balance of the account on the other side does not change and nothing is left hidden."""
    ids = [r[0] for r in db.session.query(Transaction.transfer_id)
           .filter(Transaction.account_id == acct.id, Transaction.transfer_id.isnot(None))]
    if ids:
        other = Transaction.query.filter(Transaction.user_id == user.id, Transaction.transfer_id.in_(ids),
                                         Transaction.account_id != acct.id)
        other.filter(Transaction.amount > 0).update(
            {"type": TransactionType.INCOME, "transfer_id": None, "category": OTHER_INCOME}, synchronize_session=False)
        other.filter(Transaction.amount < 0).update(
            {"type": TransactionType.EXPENSE, "transfer_id": None, "category": OTHER_EXPENSE}, synchronize_session=False)
    Transaction.query.filter_by(account_id=acct.id).delete(synchronize_session=False)
    db.session.delete(acct)
    db.session.commit()
