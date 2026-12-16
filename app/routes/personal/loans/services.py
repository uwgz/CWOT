"""Loan rules: lending and borrowing move real cash as "loan" transactions, which change balances but are never
income or expenses."""
from app.extensions import db
from app.models import PersonalAccount as Account, PersonalLoan as Loan, PersonalTransaction as Transaction
from app.models.personal.finance import LOAN_CATEGORY, LoanDirection, LoanStatus, TransactionType
from app.utils.currency import convert, to_base
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)


class LoanError(ValueError):
    pass


def loan_rows(user):
    loans = Loan.query.filter_by(user_id=user.id).all()
    loans.sort(key=lambda l: (l.repaid, -l.id))
    return [dict(id=l.id, person=l.person, direction=l.direction.value, currency=l.currency,
                 principal=l.principal, rate=l.rate, paid=l.paid_so_far, total_due=l.total_due, left=l.left,
                 outstanding=l.outstanding,
                 due_date=l.due_date.isoformat() if l.due_date else "",
                 status=l.effective_status.value, repaid=l.repaid,
                 start_date=l.start_date.isoformat() if l.start_date else "") for l in loans]


def loan_totals(rows):
    """(lent, owed) still out, in the base currency: each loan's amount minus what was already repaid."""
    lent = sum(to_base(r["outstanding"], r["currency"]) for r in rows if r["direction"] == LoanDirection.LENT)
    owed = sum(to_base(r["outstanding"], r["currency"]) for r in rows if r["direction"] == LoanDirection.BORROWED)
    return lent, owed


def _own_account(user, account_id):
    return Account.query.filter_by(id=account_id, user_id=user.id).first() if account_id else None


def _record_cash(user, loan, acct, on, amount, sign, note):
    """Put the cash that moved because of a loan on one of the person's accounts. The amount is in the loan's
    currency and is converted to the account's. False when it rounds to nothing (nothing was recorded)."""
    value = round_to_cents(convert(amount, loan.currency, acct.currency))
    if value <= 0:
        return False
    db.session.add(Transaction(user_id=user.id, account_id=acct.id, loan_id=loan.id, date=on,
                               amount=sign * value, type=TransactionType.LOAN, category=LOAN_CATEGORY, note=note))
    return True


def add_loan(user, *, person, direction, currency, principal, rate, start_date, due_date, account_id):
    """Create a loan and record its cash on the chosen account. Returns the message to show. Commits."""
    if due_date < start_date:
        raise LoanError("Loan not saved. The due date cannot be before the start date.")
    acct = _own_account(user, account_id)
    if acct is None:
        raise LoanError("Loan not saved. Choose one of your accounts.")
    loan = Loan(user_id=user.id, person=person, direction=LoanDirection(direction), currency=currency,
                principal=abs(principal), rate=rate, start_date=start_date, due_date=due_date)
    db.session.add(loan)
    db.session.flush()  # gives the loan its id
    lent = loan.direction == LoanDirection.LENT
    if not _record_cash(user, loan, acct, start_date, loan.principal, -1 if lent else 1,
                        f"Loan to {person}" if lent else f"Loan from {person}"):
        db.session.rollback()
        raise LoanError("Loan not saved. That amount is too small to record in this account.")
    db.session.commit()
    return f"Loan added and recorded in {acct.name}."


def repay_loan(user, lid, *, account_id, on, amount, close=False):
    """Record a repayment (interest included). The loan closes once everything is paid, or now when close is True.
    Commits."""
    loan = Loan.query.filter_by(id=lid, user_id=user.id).first()
    if not loan:
        raise LoanError("Loan not found.")
    if loan.repaid:
        raise LoanError("That loan is already repaid.")
    acct = _own_account(user, account_id)
    if acct is None:
        raise LoanError("Choose one of your accounts.")
    lent = loan.direction == LoanDirection.LENT
    if not _record_cash(user, loan, acct, on, amount, 1 if lent else -1,
                        f"Repayment from {loan.person}" if lent else f"Repayment to {loan.person}"):
        raise LoanError("That amount is too small to record in this account.")
    loan.paid = round_to_cents(loan.paid_so_far + amount)
    if close or loan.paid_so_far >= loan.total_due - 0.005:
        loan.status = LoanStatus.SETTLED
    db.session.commit()
    if loan.repaid:
        return f"Repayment recorded in {acct.name}. The loan is fully repaid and closed."
    return (f"Repayment recorded in {acct.name}. {loan.left:,.2f} {loan.currency} "
            f"{'still to receive' if lent else 'still to pay'}.")


def delete_loan(user, lid):
    """Delete a loan. Cash already recorded for it stays on the account (that money did move), just unlinked."""
    Transaction.query.filter_by(user_id=user.id, loan_id=lid).update({"loan_id": None}, synchronize_session=False)
    Loan.query.filter_by(id=lid, user_id=user.id).delete(synchronize_session=False)
    db.session.commit()
