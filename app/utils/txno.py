"""Transaction numbers: a prefix per kind of record + a number counting up per company (all branches), e.g. S-INV-12.

    S-INV  sale            INC  income (by hand)    EXP  expense (by hand)    P-INV  stock purchase
    SRL    salary          REN  rental              MK   production run
    R-S    sale return     R-P  purchase return     DEP  depreciation (a month of one property)

Numbers start with 2 digits (REN-01) and grow as needed. The last number given is kept in txn_counters and never
goes down, so a deleted number is never reused. A sale's number is its sale number (Business.last_sale_number).
Numbers are given on first save (before_flush); a sale's, purchase's or salary's Finance entry shares its number.
"""
from sqlalchemy import event
from sqlalchemy.orm import Session

PREFIXES = {"sale": "S-INV", "income": "INC", "expense": "EXP", "stock": "P-INV", "salary": "SRL", "rental": "REN",
            "production": "MK", "sale_return": "R-S", "purchase_return": "R-P", "depreciation": "DEP"}
_COUNTERS = "txn_counters"          # session.info: {(business_id, prefix): TxnCounter} in use this transaction


def fmt(prefix, n):
    return f"{prefix}-{n:02d}"


def sale_no(number):
    return fmt(PREFIXES["sale"], number)


def kind_of(tx):
    """Which prefix a Finance entry gets."""
    from app.models.business.finance import money_in   # models import this module

    source = tx.source or ""
    if source in ("sale", "sale_payment"):
        return "sale"
    if source == "stock_movement":
        return "stock"
    if source == "salary_payment" or tx.kind == "salary":
        return "salary"
    if source in ("rental", "rental_purchase"):
        return "rental"
    if source in ("production", "sale_return", "purchase_return", "depreciation"):
        return source
    return "income" if money_in(tx.kind) else "expense"


def family(session, business_id):
    """(company id, [ids of the company and its branches])."""
    from app.models import Business

    with session.no_autoflush:
        parent = session.query(Business.parent_id).filter(Business.id == business_id).scalar()
        company_id = parent or business_id
        ids = [company_id] + [i for (i,) in session.query(Business.id).filter(Business.parent_id == company_id)]
    return company_id, ids


def new_no(business_id, kind, session=None):
    """The next number of this kind, e.g. new_no(3, "rental") -> "REN-08"."""
    from app.models import TxnCounter

    if session is None:
        from app.extensions import db
        session = db.session
    prefix = PREFIXES[kind]
    business_id, _ = family(session, business_id)
    counters = session.info.setdefault(_COUNTERS, {})
    counter = counters.get((business_id, prefix))
    if counter is None:
        with session.no_autoflush:
            counter = (session.query(TxnCounter).filter_by(business_id=business_id, prefix=prefix)
                       .with_for_update().first())       # two people saving at once wait in turn
            if counter is None:
                counter = TxnCounter(business_id=business_id, prefix=prefix, last=0)
                session.add(counter)
        counters[(business_id, prefix)] = counter
    counter.last += 1
    return fmt(prefix, counter.last)


def _number_new_records(session, flush_context, instances):
    from app.models import SalaryPayment, Sale, StockMovement, Transaction

    for obj in list(session.new):
        if getattr(obj, "txn_no", "x") or not getattr(obj, "business_id", None):
            continue
        if isinstance(obj, Sale):
            obj.txn_no = sale_no(obj.number) if obj.number else new_no(obj.business_id, "sale", session)
        elif isinstance(obj, StockMovement):
            if (obj.quantity or 0) > 0:                         # purchases and opening stock
                obj.txn_no = new_no(obj.business_id, "stock", session)
        elif isinstance(obj, Transaction):
            obj.txn_no = new_no(obj.business_id, kind_of(obj), session)
        elif isinstance(obj, SalaryPayment):
            obj.txn_no = new_no(obj.business_id, "salary", session)


def _forget(session, *args):
    session.info.pop(_COUNTERS, None)


def register():
    if not event.contains(Session, "before_flush", _number_new_records):
        event.listen(Session, "before_flush", _number_new_records)
        event.listen(Session, "after_commit", _forget)
        event.listen(Session, "after_rollback", _forget)
