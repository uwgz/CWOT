"""Deleting a business and everything it owns: every table with business_id (TenantMixin), children first, in one
transaction. CountWell Personal accounts are untouched."""
from sqlalchemy import delete

from app.extensions import db
from app.models import Business, LoginCode, Role, User
from app.utils.mail import send_email


def owned_tables():
    """The tables that hold a business's rows (children first), without the businesses table itself."""
    return [t for t in reversed(db.metadata.sorted_tables)
            if "business_id" in t.c and t.name != Business.__tablename__ and not t.name.startswith("personal_")]


def delete_business(business):
    """Delete the business and all its data. Emails its administrators first. Returns {table: rows deleted}.
    The caller commits."""
    deleted = {}
    for branch in Business.query.filter_by(parent_id=business.id).all():   # its branches first (app/utils/branches.py)
        for table, rows in delete_business(branch).items():
            deleted[table] = deleted.get(table, 0) + rows
    admins = [(u.email, u.first_name) for u in User.query.filter_by(business_id=business.id, role=Role.ADMIN) if u.email]
    name, username = business.name, business.username
    user_ids = [u.id for u in User.query.with_entities(User.id).filter_by(business_id=business.id)]

    if user_ids:      # sign-in codes waiting for this business's people (they point at accounts, not the business)
        db.session.execute(delete(LoginCode).where(LoginCode.kind == "business", LoginCode.account_id.in_(user_ids)))
    for table in owned_tables():
        result = db.session.execute(delete(table).where(table.c.business_id == business.id))
        if result.rowcount:
            deleted[table.name] = result.rowcount
    db.session.execute(delete(Business.__table__).where(Business.__table__.c.id == business.id))
    for obj in [o for o in db.session.identity_map.values() if getattr(o, "business_id", None) == business.id] + [business]:
        db.session.expunge(obj)       # the rows are gone: don't let this request use (or save) stale copies

    for email, first_name in admins:
        send_email(email, f"CountWell One: {name} has been deleted", tone="danger", title=f"{name} was deleted",
                   intro=f"Hi {first_name}, the CountWell One platform administrator deleted {name} "
                         f"(business username {username}) and all its data: sales, stock, money, salaries and "
                         "the team's sign-in accounts. Nobody can sign in to it any more.",
                   note="If you didn't expect this, reply to this email or contact the CountWell One team.")
    return deleted
