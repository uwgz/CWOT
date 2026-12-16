"""Paid features: the Desktop app, Offline work and AI suggests (business), AI suggests (Personal; personal_…).

    - each runs from the day it is bought (bought on the 31st: renews on the last day of shorter months)
    - renewed in time, the months follow on; paid later, they start that day; nothing is ever owed
    - the first month of each is free; 1, 3, 6 or 12 months at a time
    - Offline work needs the Desktop app paid too
    - reminders 3 days before, and a notice the day it stops (check(), daily)

An offline session already running may still send its work back after it stops."""
import calendar
from datetime import date

from flask import has_request_context, request

from app.extensions import db

FEATURES = {
    "desktop": {"name": "Desktop app", "icon": "monitor", "fee": ("DESKTOP_MONTHLY_FEE", "5"), "needs": None,
                "what": "CountWell One for Windows: the whole business in its own window, and its downloads."},
    "offline": {"name": "Offline work", "icon": "globe", "fee": ("OFFLINE_MONTHLY_FEE", "3"), "needs": "desktop",
                "what": "One person at a time keeps working in the desktop app without internet."},
    "ai": {"name": "AI suggests", "icon": "sparkle", "fee": ("AI_MONTHLY_FEE", "2"), "needs": None,
           "what": "What to change to make more profit, worked out from the business's own numbers (app/insights)."},
}
# The features a CountWell Personal account can add (same rules, its own payments: PersonalFeaturePayment)
PERSONAL_FEATURES = {
    "ai": {"name": "AI suggests", "icon": "sparkle", "fee": ("AI_MONTHLY_FEE", "2"), "needs": None,
           "what": "What to do to reach your goal, or to be on solid ground, worked out from your own numbers."},
}
REMIND_DAYS = 3


class FeatureError(ValueError):
    pass


def day(d):
    """Dec 6, 2026 (the same on every system: no %-d)."""
    return f"{d:%b} {d.day}, {d.year}"


def long_day(d):
    return f"{d:%B} {d.day}, {d.year}"


def fee(key):
    """A feature's monthly price, in cents of SUBSCRIPTION_CURRENCY (0 while it is empty in Platform → Settings)."""
    from app.routes.platform.subscriptions import _config_fee
    name, _ = FEATURES[key]["fee"]
    return _config_fee(name)


def _currency():
    from app.routes.platform.subscriptions import fee_currency

    return fee_currency()


def shift(start, months, renew_day):
    """start + months, on renew_day (or the month's last day when it is shorter)."""
    i = start.year * 12 + start.month - 1 + months
    y, m = i // 12, i % 12 + 1
    return date(y, m, min(renew_day, calendar.monthrange(y, m)[1]))


def _payments(business_id, key):
    from app.extensions import db
    from app.models import Business, FeaturePayment
    found = db.session.get(Business, business_id) if business_id else None
    if found is not None and found.parent_id:                 # a branch: the company pays for all its branches
        business_id = found.parent_id
    # kept for this one request only (on the request itself: tests share one `g` between requests)
    cache = request.environ.setdefault("cw.feature_payments", {}) if has_request_context() else {}
    if (business_id, key) not in cache:
        cache[(business_id, key)] = (FeaturePayment.query.filter_by(business_id=business_id, feature=key)
                                     .order_by(FeaturePayment.starts_on).all())
    return cache[(business_id, key)]


def forget():
    """After recording or removing a payment in this request."""
    if has_request_context():
        request.environ.pop("cw.feature_payments", None)


def paid_until(business, key):
    """The day the feature's paid days end (it switches off that day), or None when never bought."""
    payments = _payments(business.id, key) if business is not None and business.id else []
    return max((p.ends_on for p in payments), default=None)


def own_active(business, key, today=None):
    today = today or date.today()
    business = getattr(business, "company", business)        # paid for by the company, for all its branches
    if business is None or not business.id:
        return False
    return any(p.starts_on <= today < p.ends_on for p in _payments(business.id, key))


def has(business, key, today=None):
    """The feature works today: paid for (and the feature it needs too)."""
    if not own_active(business, key, today):
        return False
    needs = FEATURES[key]["needs"]
    return needs is None or own_active(business, needs, today)


def used_free(business, key):
    business = getattr(business, "company", business)
    return any(p.free for p in _payments(business.id, key))


def state(business, key, today=None):
    """Everything the pages show about one feature of one business."""
    today = today or date.today()
    info = FEATURES[key]
    until = paid_until(business, key)
    own = own_active(business, key, today)
    needs = info["needs"]
    blocked = bool(own and needs and not own_active(business, needs, today))
    on = own and not blocked
    payments = _payments(business.id, key)
    current = next((p for p in payments if p.starts_on <= today < p.ends_on), None)
    if on:
        label = f"On until {day(until)}"
    elif blocked:
        label = f"Paid until {day(until)}, but needs the {FEATURES[needs]['name']}"
    elif until:
        label = f"Off since {day(until)}"
    else:
        label = "Off"
    return {"key": key, "name": info["name"], "icon": info["icon"], "what": info["what"], "on": on, "paid": own,
            "blocked": blocked, "until": until if own else None, "ended": until if (until and not own) else None,
            "free_now": bool(current and current.free), "free_left": not used_free(business, key),
            "label": label, "fee": fee(key), "needs": needs, "needs_name": FEATURES[needs]["name"] if needs else None,
            "days_left": (until - today).days if own and until else None,
            # the day a payment made today would end, for 1, 3, 6 and 12 months (what the payment pop-up shows)
            "ends_for": {m: next_period(business, key, m, today)[1].isoformat() for m in (1, 3, 6, 12)}}


def states(business, today=None):
    return [state(business, key, today) for key in FEATURES]


def next_period(business, key, months, today=None):
    """(starts_on, ends_on, renew_day) for months bought today."""
    today = today or date.today()
    payments = _payments(business.id, key)
    if own_active(business, key, today):                 # still working: the new months follow on
        last = max(payments, key=lambda p: p.ends_on)
        start, day = last.ends_on, last.renew_day
    else:                                                # off (or never bought): from today
        start, day = today, today.day
    return start, shift(start, months, day), day


def record(admin, business, key, *, months, amount=0, paid_on=None, method=None, note=None, free=False, today=None,
           currency_sent=None):
    """Record a payment (or the free first month). Returns the FeaturePayment. The caller commits.
    currency_sent: the currency the payment form was shown in (refused if the prices' currency changed since)."""
    from app.models import FeaturePayment
    from app.routes.platform.subscriptions import PLANS

    today = today or date.today()
    if key not in FEATURES:
        raise FeatureError("Unknown feature.")
    recorded_by = admin.email if hasattr(admin, "email") else str(admin or "").strip()
    if not recorded_by:
        raise FeatureError("Say who is recording this payment.")
    name, needs = FEATURES[key]["name"], FEATURES[key]["needs"]
    if needs and not own_active(business, needs, today):
        raise FeatureError(f"{name} needs the {FEATURES[needs]['name']}: turn that on for {business.name} first.")
    if free:
        if used_free(business, key):
            raise FeatureError(f"{business.name} already had its free month of {name}.")
        if own_active(business, key, today):
            raise FeatureError(f"{name} is already on for {business.name}.")
        months, amount, method = 1, 0, "Free"
    else:
        from app.routes.platform.subscriptions import SubscriptionError, check_currency

        try:
            check_currency(currency_sent)
        except SubscriptionError as e:
            raise FeatureError(str(e)) from None
        if months not in dict(PLANS):
            raise FeatureError("Pick 1, 3, 6 or 12 months.")
        if amount is None or amount <= 0:
            raise FeatureError("Enter the amount received.")
    start, end, day = next_period(business, key, months, today)
    payment = FeaturePayment(business_id=business.id, feature=key, starts_on=start, ends_on=end, months=months,
                             renew_day=day, amount=amount, currency=_currency() or None, free=free, paid_on=paid_on or today, method=method,
                             note=(note or "").strip()[:255] or None, recorded_by_name=recorded_by[:255])
    db.session.add(payment)
    db.session.flush()
    forget()
    return payment


def remove(payment):
    """Remove a payment entered by mistake: only the latest one of a feature (the others follow on from each other)."""
    from app.models import FeaturePayment

    latest = (FeaturePayment.query.filter_by(business_id=payment.business_id, feature=payment.feature)
              .order_by(FeaturePayment.ends_on.desc(), FeaturePayment.id.desc()).first())
    if latest is None or latest.id != payment.id:
        raise FeatureError("Only the latest payment of a feature can be removed.")
    db.session.delete(payment)
    db.session.flush()
    forget()


def history(business):
    from app.models import FeaturePayment
    return (FeaturePayment.query.filter_by(business_id=business.id)
            .order_by(FeaturePayment.starts_on.desc(), FeaturePayment.id.desc()).all())


# ---- Once a day: reminders, and the notice when a feature switches off ----------------------------------------

def check(today=None):
    """Remind 3 days before a feature stops and tell the day it does (each message once). The caller commits."""
    from app.models import Business
    from app.routes.platform.subscriptions import _tell_business, fee_currency, platform_notify, price_text
    from config import PLATFORM_PREFIX

    today = today or date.today()
    cur = fee_currency()
    for business in Business.query.filter(Business.parent_id.is_(None)).filter_by(is_active=True).order_by(Business.name):
        for key, info in FEATURES.items():
            until = paid_until(business, key)
            if until is None:
                continue
            name = info["name"]
            a_month = (f"{price_text(fee(key), cur)} a month" if cur and fee(key) else "ask CountWell One for the price")
            extra = (" Offline work stops with it." if key == "desktop" and paid_until(business, "offline") else "")
            if 0 < (until - today).days <= REMIND_DAYS:
                _tell_business(business, key=f"feat-due:{key}:{until.isoformat()}",
                               title=f"{name} switches off on {until:%B} {until.day} unless renewed",
                               body=f"{a_month[:1].upper() + a_month[1:]}. Pay CountWell One before {until:%B} {until.day} to keep it.{extra}",
                               email={"subject": f"CountWell One: {name} renews on {until:%B} {until.day}", "tone": "warning",
                                      "intro": f"The {name} of {business.name} is paid until {long_day(until)}.",
                                      "rows": [("Feature", name), ("Price", a_month),
                                               ("Switches off on", f"{long_day(until)}")],
                                      "paragraphs": ["Pay the platform administrator before then to keep it. If you "
                                                     "don't, it simply switches off: nothing is owed, and you can "
                                                     "turn it back on any time by paying." + extra]})
            elif until <= today and (today - until).days <= 7:
                _tell_business(business, key=f"feat-off:{key}:{until.isoformat()}",
                               title=f"{name} is switched off: not renewed",
                               body=f"Pay CountWell One ({a_month}) to turn it back on.{extra}",
                               email={"subject": f"CountWell One: {name} is switched off", "tone": "danger",
                                      "intro": f"The {name} of {business.name} wasn't renewed, so it switched off "
                                               f"on {long_day(until)}. Everything else keeps working, and all your "
                                               "data is kept.",
                                      "rows": [("Feature", name), ("Price", a_month)],
                                      "paragraphs": ["Nothing is owed. Pay the platform administrator whenever you "
                                                     "want it back: it switches on again straight away." + extra]})
                platform_notify("feature", f"feat-off:{business.id}:{key}:{until.isoformat()}",
                                f"{business.name}: {name} switched off (not renewed)",
                                body=f"{a_month[:1].upper() + a_month[1:]}. Record a payment to turn it back on.",
                                link=PLATFORM_PREFIX + "/")


# ---- CountWell Personal accounts: the same rules, their own payments -------------------------------------------

def _personal_payments(user_id, key):
    from app.models import PersonalFeaturePayment

    cache = request.environ.setdefault("cw.personal_feature_payments", {}) if has_request_context() else {}
    if (user_id, key) not in cache:
        cache[(user_id, key)] = (PersonalFeaturePayment.query.filter_by(personal_user_id=user_id, feature=key)
                                 .order_by(PersonalFeaturePayment.starts_on).all())
    return cache[(user_id, key)]


def _personal_forget():
    if has_request_context():
        request.environ.pop("cw.personal_feature_payments", None)


def personal_has(user, key, today=None):
    """The feature works today for this person (paid for, or their free month)."""
    today = today or date.today()
    if user is None or not getattr(user, "id", None):
        return False
    return any(p.starts_on <= today < p.ends_on for p in _personal_payments(user.id, key))


def personal_state(user, key, today=None):
    """What the pages show about one feature of one person (like state() for a business)."""
    today = today or date.today()
    info = PERSONAL_FEATURES[key]
    payments = _personal_payments(user.id, key)
    until = max((p.ends_on for p in payments), default=None)
    on = personal_has(user, key, today)
    current = next((p for p in payments if p.starts_on <= today < p.ends_on), None)
    label = f"On until {day(until)}" if on else (f"Off since {day(until)}" if until else "Off")
    start, end_day = (until, payments[-1].renew_day) if on else (today, today.day)
    return {"key": key, "name": info["name"], "icon": info["icon"], "what": info["what"], "on": on, "paid": on,
            "until": until if on else None, "ended": until if (until and not on) else None,
            "free_now": bool(current and current.free), "free_left": not any(p.free for p in payments),
            "label": label, "fee": fee(key), "days_left": (until - today).days if on and until else None,
            "ends_for": {m: shift(start, m, end_day).isoformat() for m in (1, 3, 6, 12)}}


def record_personal(admin, user, key, *, months, amount=0, paid_on=None, method=None, note=None, free=False,
                    today=None, currency_sent=None):
    """Record a payment (or the free first month) for a personal account. The caller commits."""
    from app.models import PersonalFeaturePayment
    from app.routes.platform.subscriptions import PLANS

    today = today or date.today()
    if key not in PERSONAL_FEATURES:
        raise FeatureError("Unknown feature.")
    recorded_by = admin.email if hasattr(admin, "email") else str(admin or "").strip()
    if not recorded_by:
        raise FeatureError("Say who is recording this payment.")
    name = PERSONAL_FEATURES[key]["name"]
    if free:
        if any(p.free for p in _personal_payments(user.id, key)):
            raise FeatureError(f"{user.name} already had their free month of {name}.")
        if personal_has(user, key, today):
            raise FeatureError(f"{name} is already on for {user.name}.")
        months, amount, method = 1, 0, "Free"
    else:
        from app.routes.platform.subscriptions import SubscriptionError, check_currency

        try:
            check_currency(currency_sent)
        except SubscriptionError as e:
            raise FeatureError(str(e)) from None
        if months not in dict(PLANS):
            raise FeatureError("Pick 1, 3, 6 or 12 months.")
        if amount is None or amount <= 0:
            raise FeatureError("Enter the amount received.")
    payments = _personal_payments(user.id, key)
    if personal_has(user, key, today):                    # still working: the new months follow on
        last = max(payments, key=lambda p: p.ends_on)
        start, renew = last.ends_on, last.renew_day
    else:
        start, renew = today, today.day
    payment = PersonalFeaturePayment(personal_user_id=user.id, feature=key, starts_on=start,
                                     ends_on=shift(start, months, renew), months=months, renew_day=renew,
                                     amount=amount, currency=_currency() or None, free=free, paid_on=paid_on or today,
                                     method=method, note=(note or "").strip()[:255] or None,
                                     recorded_by_name=recorded_by[:255])
    db.session.add(payment)
    db.session.flush()
    _personal_forget()
    return payment


def remove_personal(payment):
    """Remove a payment entered by mistake: only the person's latest one of that feature."""
    from app.models import PersonalFeaturePayment

    latest = (PersonalFeaturePayment.query.filter_by(personal_user_id=payment.personal_user_id, feature=payment.feature)
              .order_by(PersonalFeaturePayment.ends_on.desc(), PersonalFeaturePayment.id.desc()).first())
    if latest is None or latest.id != payment.id:
        raise FeatureError("Only the latest payment of a feature can be removed.")
    db.session.delete(payment)
    db.session.flush()
    _personal_forget()


def check_personal(today=None):
    """Like check(): a reminder 3 days before a person's feature switches off, and a notice the day it does.
    In their notifications (each message once, by its key). The caller commits."""
    from app.models import PersonalUser
    from app.routes.personal.notifications.services import add
    from app.routes.platform.subscriptions import fee_currency, price_text

    today = today or date.today()
    cur = fee_currency()
    for user in PersonalUser.query.filter(PersonalUser.subscription_off.isnot(True)):
        for key, info in PERSONAL_FEATURES.items():
            payments = _personal_payments(user.id, key)
            until = max((p.ends_on for p in payments), default=None)
            if until is None:
                continue
            name = info["name"]
            a_month = f"{price_text(fee(key), cur)} a month" if cur and fee(key) else "ask CountWell One for the price"
            if 0 < (until - today).days <= REMIND_DAYS:
                add(user, "subscription", f"{name} switches off on {until:%B} {until.day} unless renewed",
                    f"{a_month[:1].upper() + a_month[1:]}. Pay CountWell One before then to keep it.", level="warning",
                    endpoint="personal.insights.index", key=f"feat-due:{key}:{until.isoformat()}", commit=False)
            elif until <= today and (today - until).days <= 7:
                add(user, "subscription", f"{name} is switched off: not renewed",
                    f"Everything else keeps working. Pay CountWell One ({a_month}) to turn it back on.", level="warning",
                    endpoint="personal.insights.index", key=f"feat-off:{key}:{until.isoformat()}", commit=False)
