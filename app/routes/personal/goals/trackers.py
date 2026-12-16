"""Trackers on the Goals page (see app/models/personal/tracker.py and app/utils/tracker_table.py)."""
from app.extensions import db
from app.models import PersonalTracker as Tracker
from app.utils.currency import RATES, base_currency
from app.utils.tracker_table import (LIMITS, MAX_COLUMNS, MAX_ROWS, MAX_TRACKERS, TrackerError, blank,  # noqa: F401
                                     card as _card, clean, clean_title, new_code)


def trackers_of(user):
    return Tracker.query.filter_by(user_id=user.id).order_by(Tracker.updated_at.desc()).all()


def get(user, code):
    return Tracker.query.filter_by(user_id=user.id, code=(code or "").lower()).first()


def create(user, title, currency=None):
    title = clean_title(title)
    if Tracker.query.filter_by(user_id=user.id).count() >= MAX_TRACKERS:
        raise TrackerError(f"You can have at most {MAX_TRACKERS} trackers.")
    currency = (currency or "").upper()
    if currency not in RATES:
        currency = base_currency()
    code = new_code()
    while Tracker.query.filter_by(code=code).first():
        code = new_code()
    tracker = Tracker(user_id=user.id, code=code, title=title, currency=currency, data=blank())
    db.session.add(tracker)
    db.session.commit()
    return tracker


def save(tracker, raw, title=None):
    tracker.data = clean(raw)                   # a new dict, so the JSON column is saved
    if title is not None and " ".join(str(title).split()):
        tracker.title = clean_title(title)
    db.session.commit()


def delete(tracker):
    db.session.delete(tracker)
    db.session.commit()


def card(tracker):
    return dict(_card(tracker.code, tracker.title, tracker.data), currency=tracker.currency)
