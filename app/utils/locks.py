"""Rows locked while they change, so two people working at the same moment wait in turn instead of overwriting each
other (PostgreSQL: SELECT … FOR UPDATE; SQLite runs one writer at a time anyway).

Always lock products in the same order (by id): two orders sharing products then never wait on each other in a
circle (a deadlock). The values are read again from the database, not taken from what this request read before."""
from app.extensions import db
from app.utils.tenant import for_business


def locked(obj):
    """The row again, locked until the end of the transaction and up to date; None if it was deleted meanwhile."""
    model = type(obj)
    return (db.session.query(model).filter(model.id == obj.id)
            .with_for_update().populate_existing().first())


def lock_all(model, business_id, ids):
    """{id: row} for the business's rows with these ids, locked in id order and up to date."""
    ids = sorted({int(i) for i in ids})
    if not ids:
        return {}
    rows = (for_business(model, business_id).filter(model.id.in_(ids)).order_by(model.id)
            .with_for_update().populate_existing().all())
    return {r.id: r for r in rows}
