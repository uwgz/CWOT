""""Seen": an administrator marks a sale, purchase or money entry as checked; the person who recorded it is told.
An administrator's own records are seen at once."""
from app.extensions import db
from app.models import Notification, Role, SalaryPayment, Sale, SeenMark, StockMovement, Transaction, User
from app.models.mixins import utcnow
from app.utils.tenant import for_business
from app.utils.money import fmt
from config import BUSINESS_PREFIX

# kind -> (model, column holding who recorded it, link for the notification)
KINDS = {
    "sale": (Sale, "created_by_id", BUSINESS_PREFIX + "/sales/"),
    "purchase": (StockMovement, "user_id", BUSINESS_PREFIX + "/stock/"),
    "transaction": (Transaction, "created_by_id", BUSINESS_PREFIX + "/finance/"),
    "salary": (SalaryPayment, "created_by_id", BUSINESS_PREFIX + "/finance/?kind=salary&period=all"),
}
# Finance rows created by other pages point back to the real record, so a sale has one eye everywhere
SOURCE_KIND = {"sale": "sale", "stock_movement": "purchase", "salary_payment": "salary"}


def describe(kind, record, currency):
    if kind == "sale":
        return f"order {record.invoice_no} ({fmt(record.total, currency, True)})"
    if kind == "purchase":
        return f"stock purchase: {record.product.name} × {record.quantity:,}"
    if kind == "salary":
        return f"salary payment to {record.employee_name}"
    return f"{record.kind} “{record.description}” ({fmt(record.amount, currency, True)})"


def creator_id(kind, record):
    return getattr(record, KINDS[kind][1])


def tx_key(tx):
    """(kind, id) of the eye for a Finance row."""
    if tx.source in SOURCE_KIND and tx.source_id:
        return SOURCE_KIND[tx.source], tx.source_id
    return "transaction", tx.id


def marks(business_id, pairs):
    """{(kind, id): SeenMark} for the given (kind, id) pairs."""
    by_kind = {}
    for kind, rid in pairs:
        by_kind.setdefault(kind, set()).add(rid)
    found = {}
    for kind, ids in by_kind.items():
        for m in for_business(SeenMark, business_id).filter(SeenMark.kind == kind, SeenMark.record_id.in_(ids)):
            found[(kind, m.record_id)] = m
    return found


def get_record(business_id, kind, record_id):
    model = KINDS[kind][0]
    record = for_business(model, business_id).filter(model.id == record_id).first()
    if record is not None and kind == "purchase" and record.kind == "sale":
        return None   # stock that left through a sale is covered by the sale itself
    return record


def _note_key(kind, record_id):
    return f"seen:{kind}:{record_id}"


def set_seen(user, kind, record, seen):
    """Tick (seen=True) or untick the eye. Returns the SeenMark or None."""
    mark = for_business(SeenMark, user.business_id).filter_by(kind=kind, record_id=record.id).first()
    who = creator_id(kind, record)
    if seen:
        if mark is None:
            mark = SeenMark(business_id=user.business_id, kind=kind, record_id=record.id, seen_by_id=user.id, seen_at=utcnow())
            db.session.add(mark)
            db.session.flush()
        creator = db.session.get(User, who) if who else None
        if creator is not None and creator.id != user.id and creator.business_id == user.business_id:
            from app.routes.business.notifications.services import notify   # here to avoid a circular import

            notify(user.business_id, [creator], kind="seen", key=_note_key(kind, record.id),
                   title=f"{user.first_name} has seen your {describe(kind, record, user.business.currency)}",
                   link=KINDS[kind][2])
        return mark
    if mark is not None:
        db.session.delete(mark)
    # Take back the "has seen" notification (so it can be sent again if ticked again)
    Notification.query.filter_by(business_id=user.business_id, key=_note_key(kind, record.id)).delete(synchronize_session=False)
    return None


def auto_seen(user, kind, record_id):
    """Records an administrator makes are seen at once (no notification)."""
    if user.has_role(Role.ADMIN):
        db.session.add(SeenMark(business_id=user.business_id, kind=kind, record_id=record_id, seen_by_id=user.id, seen_at=utcnow()))


def forget(business_id, kind, record_id):
    """A record was deleted: remove its mark and its notification."""
    for_business(SeenMark, business_id).filter_by(kind=kind, record_id=record_id).delete(synchronize_session=False)
    Notification.query.filter_by(business_id=business_id, key=_note_key(kind, record_id)).delete(synchronize_session=False)


def shell_counts(user, admin):
    """The numbers on every page in one database question:
    (unread notifications, {"sales": n, "stock": n}, unread messages)."""
    from app.models import Notification

    unread = (db.session.query(db.func.count(Notification.id))
              .filter(Notification.user_id == user.id, Notification.read_at.is_(None), Notification.deleted_at.is_(None))
              .scalar_subquery())
    from app.routes.business.messages.services import unread_query

    messages = unread_query(user).scalar_subquery()
    if not admin:
        n_unread, n_messages = db.session.query(unread, messages).one()
        return n_unread or 0, {}, n_messages or 0
    bid = user.business_id

    def seen_ids(kind):
        return db.session.query(SeenMark.record_id).filter(SeenMark.business_id == bid, SeenMark.kind == kind)

    sales = (db.session.query(db.func.count(Sale.id)).filter(Sale.business_id == bid, ~Sale.id.in_(seen_ids("sale")))
             .scalar_subquery())
    stock = (db.session.query(db.func.count(StockMovement.id))
             .filter(StockMovement.business_id == bid, StockMovement.kind.in_(("purchase", "opening")),
                     ~StockMovement.id.in_(seen_ids("purchase"))).scalar_subquery())
    n_unread, n_sales, n_stock, n_messages = db.session.query(unread, sales, stock, messages).one()
    return n_unread or 0, {"sales": n_sales or 0, "stock": n_stock or 0}, n_messages or 0

