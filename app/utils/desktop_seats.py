"""Who may use the desktop app: one code per computer. The platform sets how many (codes are made); the business's
administrator gives each to one person for good; that person may then download and sign in while the Desktop app
feature is paid."""
from flask import has_request_context, request

from app.extensions import db


class SeatError(ValueError):
    pass


def codes(business):
    """The business's codes, oldest first (given ones and the ones still to give)."""
    from app.models import DownloadCode
    return (DownloadCode.query.filter(DownloadCode.business_id == business.id, DownloadCode.revoked_at.is_(None))
            .order_by(DownloadCode.id).all())


def given(business):
    return [c for c in codes(business) if c.user_id]


def next_free(business):
    return next((c for c in codes(business) if not c.user_id), None)


def seat_of(user):
    """The code a person was given, or None (looked up once per request)."""
    from app.models import DownloadCode

    if user is None or getattr(user, "kind", "") != "business" or not getattr(user, "id", None):
        return None
    user = user.account                    # in a branch: the person's sign-in row has the code (given by the company)
    company_id = user.business.company.id
    cache = request.environ.setdefault("cw.seats", {}) if has_request_context() else {}
    if user.id not in cache:
        cache[user.id] = (DownloadCode.query.filter(DownloadCode.business_id.in_((user.business_id, company_id)),
                                                    DownloadCode.user_id == user.id,
                                                    DownloadCode.revoked_at.is_(None)).first())
    return cache[user.id]


def may_use(user):
    """The person may download and sign in to the desktop app: they were given a code, and it is paid for."""
    return bool(seat_of(user) and user.business is not None and user.business.company.desktop_on)


def set_count(business, count):
    """Make (or remove unused) codes so the business has `count` computers. Given codes are never removed, so the
    number can't go below them. Returns the new number. The caller commits."""
    from app.models import DownloadCode
    from app.routes.downloads import code_hash, new_code

    try:
        count = int(count)
    except (TypeError, ValueError):
        raise SeatError("The number of computers is a whole number.")
    if count < 0 or count > 500:
        raise SeatError("Between 0 and 500 computers.")
    have = codes(business)
    n_given = sum(1 for c in have if c.user_id)
    if count < n_given:
        raise SeatError(f"{business.name} has already given {n_given} codes: it can't have fewer computers than that.")
    while len(have) < count:
        code = new_code()
        dc = DownloadCode(code_hash=code_hash(code), last4=code[-4:], label=business.name, business_id=business.id)
        db.session.add(dc)
        have.append(dc)
    for extra in [c for c in reversed(have) if not c.user_id][:max(0, len(have) - count)]:
        db.session.delete(extra)
    business.desktop_seats = count
    db.session.flush()
    return count


def people_without(business):
    """People of the business who could be given a code (still working, no code yet)."""
    from app.models import User

    have = {c.user_id for c in given(business)}
    return sorted((u for u in User.query.filter_by(business_id=business.id)
                   if u.is_active_account and u.id not in have),
                  key=lambda u: (u.role != "admin", u.full_name.lower()))


def give(admin, business, code_id, user):
    """The business's administrator gives a code to one person. For good. The caller commits."""
    from app.models import DownloadCode
    from app.models.mixins import utcnow

    if not business.desktop_on:
        raise SeatError("The desktop app isn't on for this business. Ask CountWell One.")
    dc = db.session.get(DownloadCode, int(code_id or 0)) if str(code_id or "").isdigit() else None
    if dc is None or dc.business_id != business.id or dc.revoked_at:
        raise SeatError("That code isn't one of this business's.")
    if dc.user_id:
        raise SeatError("That code was already given. Choose the next one.")
    if user is None or user.business_id != business.id or not user.is_active_account:
        raise SeatError("Choose someone of this business.")
    if seat_of(user) is not None:
        raise SeatError(f"{user.full_name} already has one.")
    dc.user_id, dc.shared_at, dc.shared_by = user.id, utcnow(), admin.full_name[:120]
    if has_request_context():
        request.environ.pop("cw.seats", None)
    db.session.flush()
    return dc


def summary(business, viewer=None):
    """For Settings (website and desktop app)."""
    have = codes(business)
    nxt = next((c for c in have if not c.user_id), None)
    return {"count": len(have), "given": [c for c in have if c.user_id], "next": nxt,
            "left": sum(1 for c in have if not c.user_id), "people": people_without(business) if nxt else []}
