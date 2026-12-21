"""Subscriptions of businesses and CountWell Personal accounts (the same rules):
    - the month it is created is free; a payment covers its start month and the next ones (1, 3, 6 or 12)
    - an uncovered month: told from the 1st, switched off on SUBSCRIPTION_GRACE_DAY; reminded from the 25th
    - a payment covering this month switches it back on
    - paid features follow their own dates (app/utils/features.py)
"""
from datetime import date, timedelta

from flask import current_app
from sqlalchemy import func

from app.extensions import db
from app.models.mixins import as_utc
from app.models import (Business, Notification, PersonalSubscriptionPayment, PersonalUser, PlatformAdmin,
                        PlatformNotification, Product, Role, Sale, SubscriptionPayment, User)
from app.models.subscription import add_months, month_key, month_label
from app.utils.mail import send_email
from app.utils.money import fmt, parse
from app.utils import money
from config import BUSINESS_PREFIX, PERSONAL_PREFIX, PLATFORM_PREFIX

PLANS = [(1, "Monthly"), (3, "3 months"), (6, "6 months"), (12, "Yearly")]


class SubscriptionError(ValueError):
    pass


def set_price(name):
    """A price set in Platform → Settings, in cents of the subscription currency; None when it is empty (not set:
    the public pages say "ask us", and nothing is charged for it)."""
    text = str(current_app.config.get(name) or "").strip()
    return parse(text, fee_currency()) if text and fee_currency() else None


def _config_fee(name, fallback=None):
    """A price for billing: as set, or 0 when it is empty (nothing is charged for what has no price)."""
    return set_price(name) or 0


def default_fee():
    return _config_fee("SUBSCRIPTION_MONTHLY_FEE")


def prices_missing():
    """The prices still empty in Platform → Settings (shown as a warning on every platform page)."""
    from app.utils.platform_settings import SETTINGS

    return [s.label for s in SETTINGS if s.kind in ("fee", "currency") and not str(current_app.config.get(s.key) or "").strip()]


def fee_currency():
    """Subscriptions are paid in one currency (Platform → Settings), whatever currency a business or person keeps its own
    money in. Empty until it is set there."""
    return str(current_app.config.get("SUBSCRIPTION_CURRENCY") or "").upper()


PRICE_OF = {"business": ("SUBSCRIPTION_MONTHLY_FEE", "CountWell Business", "every business"),
            "personal": ("PERSONAL_SUBSCRIPTION_MONTHLY_FEE", "CountWell Personal", "every personal account")}


def missing_price(kind):
    """Why a business ("business") or a personal account ("personal") can't be created yet, or None. Everyone pays:
    nothing is created before the currency and its monthly price are set in Platform → Settings."""
    key, product, who = PRICE_OF[kind]
    if fee_currency() and set_price(key):
        return None
    return (f"Set the currency and the price of {product} in Platform → Settings first: {who} pays it, so nothing "
            "can be created before it is set.")


def price_text(minor, cur=None, unset="the price isn't set yet"):
    """A price or amount for people to read, always with its currency: '9.99 USD'. Never '0 ' or a number without
    its currency: with no currency or no price set yet, `unset` instead."""
    cur = cur if cur is not None else fee_currency()
    return fmt(minor, cur, True) if cur and minor else unset


def check_currency(sent=None):
    """Refused when the prices' currency isn't set or changed while the form was open (`sent`). Read fresh."""
    from app.utils import platform_settings

    platform_settings.apply_saved(current_app._get_current_object(), force=True)
    cur = fee_currency()
    if not cur:
        raise SubscriptionError("Set the currency of the prices first (Platform → Settings): then the amount can be read.")
    if sent is not None and str(sent).strip().upper() != cur:
        raise SubscriptionError(f"The currency of the prices changed to {cur} while this was open. Check the amount and "
                                "save again.")
    return cur


def fee_for(business):
    return business.monthly_fee or default_fee()


def first_month(business):
    created = as_utc(business.created_at).date() if business.created_at else date.today()
    return month_key(created)


def covered_months(business, payments=None):
    """{'2026-11': 'free' | SubscriptionPayment}: every month this business may use CountWellOne."""
    if payments is None:
        payments = SubscriptionPayment.query.filter_by(business_id=business.id).all()
    months = {first_month(business): "free"}
    for p in payments:
        for key in p.month_keys:
            months[key] = p
    return months


def status(business, today=None, payments=None):
    """Everything the platform page shows about one business's subscription."""
    return _status(covered_months(business, payments), business.is_active, business.off_reason, fee_for(business), today)


def _status(months, is_active, off_reason, fee, today=None):
    """The subscription state of a business or a personal account, from the months it may use CountWellOne."""
    today = today or date.today()
    this, nxt = month_key(today), add_months(month_key(today), 1)
    paid_until = None
    if this in months:
        paid_until = this
        while add_months(paid_until, 1) in months:
            paid_until = add_months(paid_until, 1)
    first_unpaid = this
    while first_unpaid in months:
        first_unpaid = add_months(first_unpaid, 1)

    if not is_active and off_reason != "unpaid":
        state, label = "manual", "Switched off"
    elif this not in months:
        state, label = "unpaid", f"Not paid for {month_label(this, True)}"
    elif nxt not in months:
        state, label = "due", f"Due for {month_label(nxt, True)}"
    else:
        state, label = "paid", f"Paid until {month_label(paid_until, True)}"
    end = None
    if paid_until:
        y, m = (int(x) for x in add_months(paid_until, 1).split("-"))
        end = date(y, m, 1) - timedelta(days=1)            # last day CountWellOne can be used
    return {"state": state, "label": label, "this": this, "next": nxt, "next_short": month_label(nxt, True), "paid_until": paid_until, "runs_until": end,
            "first_unpaid": first_unpaid, "covers_this": this in months, "covers_next": nxt in months,
            "fee": fee, "months": months}


# ---- Notifications for the platform administrator ----------------------------------------------

def platform_notify(kind, key, title, body=None, link=None, email=None):
    """One platform notification (never twice for the same key); optionally emailed to every platform admin."""
    if PlatformNotification.query.filter_by(key=key[:80]).first():
        return None
    note = PlatformNotification(kind=kind, key=key[:80], title=title[:160], body=(body or "")[:400] or None, link=link)
    db.session.add(note)
    db.session.flush()
    if email is not None:
        for admin in PlatformAdmin.query.all():
            content = {"title": title, "intro": body, "button": ("Open the platform", link or PLATFORM_PREFIX + "/"),
                       "note": "Sent to the CountWellOne platform administrator. It is also in your platform notifications."}
            content.update(email)
            subject = content.pop("subject", None) or f"CountWell Platform: {title}"
            send_email(admin.email, subject, **content)
    return note


def business_admins(business):
    return [u for u in User.query.filter_by(business_id=business.id, role=Role.ADMIN) if u.is_active_account]


def _tell_business(business, *, key, title, body, email):
    from app.routes.business.notifications.services import notify   # here to avoid a circular import

    notify(business.id, business_admins(business), kind="subscription", key=key, title=title, body=body,
           link=None, email=dict({"button": ("Sign in to CountWellOne", BUSINESS_PREFIX + "/login"),
                                  "business": None}, **email))   # CountWellOne's own email about its subscription


# ---- Recording payments ------------------------------------------------------------------------

def record_payment(admin, business, *, start_month, months, amount, paid_on, method, note=None, today=None,
                   currency_sent=None):
    """admin: the PlatformAdmin entering it, or a short label when it comes from somewhere else ("Demo data")."""
    today = today or date.today()
    recorded_by = admin.email if hasattr(admin, "email") else str(admin or "").strip()
    if not recorded_by:
        raise SubscriptionError("Say who is recording this payment.")
    cur = check_currency(currency_sent)
    if months not in dict(PLANS):
        raise SubscriptionError("Pick monthly, 3 months, 6 months or yearly.")
    if amount <= 0:
        raise SubscriptionError("Enter the amount received.")
    if start_month < first_month(business):
        raise SubscriptionError(f"{business.name} started in {month_label(first_month(business))}.")
    covered = covered_months(business)
    keys = [add_months(start_month, i) for i in range(months)]
    clash = [k for k in keys if k in covered]
    if clash:
        why = "is free (its first month)" if covered[clash[0]] == "free" else "is already paid"
        raise SubscriptionError(f"{month_label(clash[0])} {why}. Start from {month_label(_first_free(covered, start_month))}.")

    payment = SubscriptionPayment(business_id=business.id, start_month=start_month, months=months, amount=amount,
                                  currency=cur, paid_on=paid_on, method=method, note=note or None,
                                  recorded_by_id=getattr(admin, "id", None), recorded_by_name=recorded_by[:255])
    db.session.add(payment)
    business.monthly_fee = money.divide_rounding_half_up(amount, months)      # remembered as this business's price for next time
    db.session.flush()

    switched_on = False
    if not business.is_active and business.off_reason == "unpaid" and month_key(today) in covered_months(business):
        business.is_active, business.off_reason = True, None
        switched_on = True

    st = status(business, today)
    rows = [("Business", business.name), ("Period", payment.period_label), ("Plan", payment.plan),
            ("Amount", f"{fmt(amount, cur, True)}"), ("Paid on", f"{paid_on:%B} {paid_on.day}, {paid_on.year}"), ("Method", method)]
    if st["runs_until"]:
        rows.append(("CountWellOne works until", f"{st['runs_until']:%B} {st['runs_until'].day}, {st['runs_until'].year}"))
    _tell_business(business, key=f"sub-paid:{payment.id}", title=f"Payment received for {payment.period_label}",
                   body=f"{fmt(amount, cur, True)} · thank you!" + (" Your business is active again." if switched_on else ""),
                   email={"subject": f"CountWellOne: payment received — {payment.period_label}", "tone": "success",
                          "intro": f"Thank you! We received {fmt(amount, cur, True)} for {business.name}'s CountWellOne subscription."
                                   + (" Your business is switched back on — everyone can sign in again." if switched_on else ""),
                          "rows": rows, "note": "Keep this email as your receipt."})
    return payment, switched_on


def _first_free(covered, start):
    key = start
    while key in covered:
        key = add_months(key, 1)
    return key


def delete_payment(payment):
    """Remove a payment entered by mistake. The business may then be switched off at the next check."""
    Notification.query.filter_by(business_id=payment.business_id, key=f"sub-paid:{payment.id}").delete(synchronize_session=False)
    db.session.delete(payment)


# ---- The daily check ---------------------------------------------------------------------------

def check_subscriptions(today=None, personal_out=None):
    """Switch off unpaid businesses and remind about next month, then the same for Personal accounts (added to
    personal_out). Returns the businesses switched off. Safe to run often. The caller commits."""
    today = today or date.today()
    people_off = check_personal_subscriptions(today)
    if personal_out is not None:
        personal_out.extend(people_off)
    this, nxt = month_key(today), add_months(month_key(today), 1)
    reminder_day = current_app.config.get("SUBSCRIPTION_REMINDER_DAY", 25)
    grace = current_app.config.get("SUBSCRIPTION_GRACE_DAY", 5)
    off_day = date(today.year, today.month, min(grace, 28))
    switched_off = []
    from app.utils import features

    features.check(today)                     # Desktop app, Offline work, AI suggests: reminders and "switched off" notices
    features.check_personal(today)            # AI suggests of personal accounts: the same
    for business in Business.query.filter(Business.parent_id.is_(None)).order_by(Business.name):
        st = status(business, today)
        cur = fee_currency()
        if business.is_active and not st["covers_this"] and today < off_day:
            _tell_business(business, key=f"sub-late:{this}", title=f"{month_label(this)} isn't paid: {business.name} switches off on {off_day:%B} {off_day.day}",
                           body=f"{price_text(st['fee'], cur, 'Ask CountWellOne for the price')} — pay before {off_day:%B} {off_day.day} to keep using CountWellOne.",
                           email={"subject": f"CountWellOne: {month_label(this)} isn't paid yet", "tone": "danger",
                                  "intro": f"The CountWellOne subscription of {business.name} for {month_label(this)} "
                                           f"hasn't been paid. It keeps working until {off_day:%B} {off_day.day}, then it "
                                           "is switched off until it is paid.",
                                  "rows": [("Month", month_label(this)), ("Amount", price_text(st['fee'], cur, "Ask CountWellOne")),
                                           ("Pay before", f"{off_day:%B} {off_day.day}, {off_day.year}")],
                                  "paragraphs": ["Your data is always kept."]})
        elif business.is_active and not st["covers_this"]:
            business.is_active, business.off_reason = False, "unpaid"
            switched_off.append(business)
            _tell_business(business, key=f"sub-off:{this}", title=f"{business.name} is switched off: {month_label(this)} isn't paid",
                           body="Pay the CountWellOne subscription to switch it back on. Your data is kept.",
                           email={"subject": f"CountWellOne: {business.name} is switched off", "tone": "danger",
                                  "intro": f"The CountWellOne subscription for {month_label(this)} hasn't been paid, so {business.name} "
                                           "has been switched off: nobody can sign in. All your data is kept.",
                                  "rows": [("Month", month_label(this)), ("Amount", price_text(st['fee'], cur, "Ask CountWellOne"))],
                                  "paragraphs": ["Pay the platform administrator and your business is switched back on straight away."],
                                  "button": None})
            platform_notify("off", f"off:{business.id}:{this}", f"{business.name} was switched off — {month_label(this)} not paid",
                            body=f"Monthly fee {price_text(st['fee'], cur, 'not set')}. Record a payment to switch it back on.",
                            link=PLATFORM_PREFIX + "/subscriptions", email={"tone": "danger"})
        elif business.is_active and today.day >= reminder_day and not st["covers_next"]:
            switch_day = date(int(nxt[:4]), int(nxt[5:]), min(grace, 28))
            _tell_business(business, key=f"sub-due:{nxt}", title=f"Your CountWellOne subscription for {month_label(nxt)} is due",
                           body=f"{price_text(st['fee'], cur, 'Ask CountWellOne for the price')} — pay before {switch_day:%B} {switch_day.day} to keep using CountWellOne.",
                           email={"subject": f"CountWellOne: subscription for {month_label(nxt)} is due", "tone": "warning",
                                  "intro": f"The CountWellOne subscription for {business.name} for {month_label(nxt)} isn't paid yet.",
                                  "rows": [("Month", month_label(nxt)), ("Amount", price_text(st['fee'], cur, "Ask CountWellOne")),
                                           ("Pay before", f"{switch_day:%B} {switch_day.day}, {switch_day.year}")],
                                  "paragraphs": ["If it isn't paid by then, the business is switched off until it is. "
                                                 "Your data is always kept."]})
            platform_notify("due", f"due:{business.id}:{nxt}", f"{business.name} hasn't paid for {month_label(nxt)}",
                            body=f"{price_text(st['fee'], cur, 'Price not set')} · it will be switched off on {switch_day:%B} {switch_day.day} if unpaid.",
                            link=PLATFORM_PREFIX + "/subscriptions")
    return switched_off


def claim_day(today=None):
    """True for the first caller of the day, across every server instance (a row in schema_marks), else False.
    On Vercel each new instance starts with an empty memory, so memory alone would run the daily work again."""
    from sqlalchemy.exc import IntegrityError

    from app.models import SchemaMark

    key = f"daily:{(today or date.today()).isoformat()}"
    if db.session.get(SchemaMark, key) is not None:
        return False
    db.session.add(SchemaMark(name=key))
    try:
        db.session.commit()
    except IntegrityError:                     # another instance claimed it a moment ago
        db.session.rollback()
        return False
    return True


def check_once_a_day(app):
    """The daily work (subscriptions, the quote of the day) on the first page opened each day."""
    today = date.today()
    if app.extensions.get("subscriptions_checked") == today or not app.config.get("SUBSCRIPTION_AUTO_CHECK", True):
        return
    app.extensions["subscriptions_checked"] = today
    try:
        if not claim_day(today):
            return
    except Exception:                           # can't tell: run anyway
        db.session.rollback()
    try:
        check_subscriptions(today)
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Subscription check failed")
    if app.config.get("DAILY_QUOTES", True):
        from app.routes.business.notifications.services import daily_quote_alerts

        try:
            daily_quote_alerts(today)                  # the quote of the day to everyone in every business
            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("Daily quote failed")
    daily_tidy(app)
    # today's exchange rates, when no daily cron does it
    if not app.config.get("CRON_SECRET"):
        from app.utils import fx

        try:
            fx.refresh(app)
        except Exception:  # noqa: BLE001 — never let the rates stop a page
            db.session.rollback()
            app.logger.warning("Exchange rates not refreshed", exc_info=True)


def daily_tidy(app):
    """Old counts of the per-visitor limits (app/utils/ratelimit.py) and expired sign-in codes leave the database;
    depreciation entries due are written (finance/depreciation.py); blog stories whose day came are emailed to the
    subscribers (app/utils/newsletter.py).
    (Exchange rates: the daily cron, or without it the first page of the day — check_once_a_day.)"""
    from app.routes.api.tokens import forget_old as forget_old_tokens
    from app.utils.ratelimit import forget_old

    from app.utils import submit_once

    try:
        forget_old()
        forget_old_tokens()
        submit_once.forget_old()
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        app.logger.warning("Tidying the rate limits failed", exc_info=True)
    from app.routes.business.finance.depreciation import post_all

    try:                                            # each property's depreciation entry for the month just over
        post_all()
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        app.logger.exception("Depreciation entries not written")
    from app.utils.newsletter import tell_due

    try:                                            # a blog story dated today: its email to the subscribers
        tell_due()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        app.logger.exception("Blog emails not sent")


# ---- A glimpse of each business (counts only — the platform never sees amounts of a business) ----

def glimpse(business_ids, today=None):
    today = today or date.today()
    start = today.replace(day=1)
    out = {bid: {"people": 0, "last_sign_in": None, "sales_month": 0, "products": 0, "last_sale": None} for bid in business_ids}
    for bid, n, last in (db.session.query(User.business_id, func.count(User.id), func.max(User.last_login_at))
                         .group_by(User.business_id)):
        if bid in out:
            out[bid]["people"], out[bid]["last_sign_in"] = n, last
    for bid, n in db.session.query(Sale.business_id, func.count(Sale.id)).filter(Sale.sold_on >= start).group_by(Sale.business_id):
        if bid in out:
            out[bid]["sales_month"] = n
    for bid, last in db.session.query(Sale.business_id, func.max(Sale.sold_on)).group_by(Sale.business_id):
        if bid in out:
            out[bid]["last_sale"] = last
    for bid, n in (db.session.query(Product.business_id, func.count(Product.id)).filter(Product.is_active.is_(True))
                   .group_by(Product.business_id)):
        if bid in out:
            out[bid]["products"] = n
    return out


# ---- CountWell Personal: the same rules for one person ------------------------------------------

def default_personal_fee():
    return _config_fee("PERSONAL_SUBSCRIPTION_MONTHLY_FEE")


def personal_fee(user):
    return user.monthly_fee or default_personal_fee()


def personal_first_month(user):
    return month_key(as_utc(user.created_at).date() if user.created_at else date.today())


def personal_covered(user, payments=None):
    """{'2026-11': 'free' | PersonalSubscriptionPayment}: every month this person may use CountWell Personal."""
    if payments is None:
        payments = PersonalSubscriptionPayment.query.filter_by(personal_user_id=user.id).all()
    months = {personal_first_month(user): "free"}
    for p in payments:
        for key in p.month_keys:
            months[key] = p
    return months


def personal_status(user, today=None, payments=None):
    return _status(personal_covered(user, payments), not user.switched_off, user.off_reason, personal_fee(user), today)


def _tell_person(user, *, key, title, body, level, email):
    """A notification in CountWell Personal and an email. The caller commits."""
    from app.routes.personal.notifications.services import add   # here to avoid a circular import

    add(user, "subscription", title, body, level=level, endpoint="personal.settings.index", key=key, commit=False)
    content = {"title": title, "intro": body, "button": ("Open CountWell Personal", PERSONAL_PREFIX + "/login")}
    content.update(email)
    send_email(user.email, content.pop("subject"), **content)


def record_personal_payment(admin, user, *, start_month, months, amount, paid_on, method, note=None, today=None,
                            currency_sent=None):
    """Like record_payment, for a personal account. Returns (payment, switched_on)."""
    today = today or date.today()
    recorded_by = admin.email if hasattr(admin, "email") else str(admin or "").strip()
    if not recorded_by:
        raise SubscriptionError("Say who is recording this payment.")
    cur = check_currency(currency_sent)
    if months not in dict(PLANS):
        raise SubscriptionError("Pick monthly, 3 months, 6 months or yearly.")
    if amount <= 0:
        raise SubscriptionError("Enter the amount received.")
    first = personal_first_month(user)
    if start_month < first:
        raise SubscriptionError(f"{user.name}'s account started in {month_label(first)}.")
    covered = personal_covered(user)
    keys = [add_months(start_month, i) for i in range(months)]
    clash = [k for k in keys if k in covered]
    if clash:
        why = "is free (the first month)" if covered[clash[0]] == "free" else "is already paid"
        raise SubscriptionError(f"{month_label(clash[0])} {why}. Start from {month_label(_first_free(covered, start_month))}.")

    payment = PersonalSubscriptionPayment(personal_user_id=user.id, start_month=start_month, months=months, amount=amount,
                                          currency=cur, paid_on=paid_on, method=method, note=note or None,
                                          recorded_by_id=getattr(admin, "id", None), recorded_by_name=recorded_by[:255])
    db.session.add(payment)
    user.monthly_fee = money.divide_rounding_half_up(amount, months)
    db.session.flush()

    switched_on = False
    if user.switched_off and user.off_reason == "unpaid" and month_key(today) in personal_covered(user):
        user.subscription_off, user.off_reason = False, None
        switched_on = True

    st = personal_status(user, today)
    rows = [("Account", user.email), ("Period", payment.period_label), ("Plan", payment.plan), ("Amount", f"{fmt(amount, cur, True)}"),
            ("Paid on", f"{paid_on:%B} {paid_on.day}, {paid_on.year}"), ("Method", method)]
    if st["runs_until"]:
        rows.append(("CountWell Personal works until", f"{st['runs_until']:%B} {st['runs_until'].day}, {st['runs_until'].year}"))
    _tell_person(user, key=f"sub-paid:{payment.id}", title=f"Payment received for {payment.period_label}", level="success",
                 body=f"{fmt(amount, cur, True)} · thank you!" + (" You can sign in again." if switched_on else ""),
                 email={"subject": f"CountWell Personal: payment received — {payment.period_label}", "tone": "success",
                        "intro": f"Thank you, {user.name.split()[0]}! We received {fmt(amount, cur, True)} for your CountWell Personal "
                                 "subscription." + (" Your account is switched back on." if switched_on else ""),
                        "rows": rows, "note": "Keep this email as your receipt."})
    return payment, switched_on


def delete_personal_payment(payment):
    """Remove a personal payment entered by mistake. The account may then be switched off at the next check."""
    from app.models import PersonalNotification

    if payment.personal_user_id is not None:
        PersonalNotification.query.filter_by(user_id=payment.personal_user_id,
                                             dedupe_key=f"sub-paid:{payment.id}").delete(synchronize_session=False)
    db.session.delete(payment)


def set_personal_switched_off(user, off):
    """The platform switches a personal account off (or back on) by hand. The caller commits."""
    user.subscription_off, user.off_reason = (True, "manual") if off else (False, None)


def check_personal_subscriptions(today=None):
    """check_subscriptions for CountWell Personal. Returns the people switched off. The caller commits."""
    today = today or date.today()
    this, nxt = month_key(today), add_months(month_key(today), 1)
    reminder_day = current_app.config.get("SUBSCRIPTION_REMINDER_DAY", 25)
    payments = {}
    for p in PersonalSubscriptionPayment.query.all():
        payments.setdefault(p.personal_user_id, []).append(p)
    cur, switched_off = fee_currency(), []
    for user in PersonalUser.query.order_by(PersonalUser.name):
        st = personal_status(user, today, payments.get(user.id, []))
        if not user.switched_off and not st["covers_this"]:
            user.subscription_off, user.off_reason = True, "unpaid"
            switched_off.append(user)
            _tell_person(user, key=f"sub-off:{this}", level="danger",
                         title=f"CountWell Personal is switched off: {month_label(this)} isn't paid",
                         body="Pay the CountWellOne subscription to sign in again. All your data is kept.",
                         email={"subject": "CountWell Personal: your account is switched off", "tone": "danger",
                                "intro": f"Your CountWell Personal subscription for {month_label(this)} hasn't been paid, so your "
                                         "account is switched off: you can't sign in until it is paid. All your data is kept.",
                                "rows": [("Month", month_label(this)), ("Amount", price_text(st['fee'], cur, "Ask CountWellOne"))],
                                "paragraphs": ["Pay the CountWellOne team and your account is switched back on straight away."],
                                "button": None})
            platform_notify("off", f"poff:{user.id}:{this}", f"{user.name} (Personal) was switched off — {month_label(this)} not paid",
                            body=f"Monthly fee {price_text(st['fee'], cur, 'not set')}. Record a payment to switch the account back on.",
                            link=PLATFORM_PREFIX + "/personal", email={"tone": "danger"})
        elif not user.switched_off and today.day >= reminder_day and not st["covers_next"]:
            switch_day = date(int(nxt[:4]), int(nxt[5:]), 1)
            _tell_person(user, key=f"sub-due:{nxt}", level="warning",
                         title=f"Your CountWell Personal subscription for {month_label(nxt)} is due",
                         body=f"{price_text(st['fee'], cur, 'Ask CountWellOne for the price')} — pay before {switch_day:%B} 1 to keep using CountWell Personal.",
                         email={"subject": f"CountWell Personal: subscription for {month_label(nxt)} is due", "tone": "warning",
                                "intro": f"Your CountWell Personal subscription for {month_label(nxt)} isn't paid yet.",
                                "rows": [("Month", month_label(nxt)), ("Amount", price_text(st['fee'], cur, "Ask CountWellOne")),
                                         ("Pay before", f"{switch_day:%B} 1, {switch_day.year}")],
                                "paragraphs": ["If it isn't paid by then, your account is switched off until it is. "
                                               "Your data is always kept."]})
            platform_notify("due", f"pdue:{user.id}:{nxt}", f"{user.name} (Personal) hasn't paid for {month_label(nxt)}",
                            body=f"{price_text(st['fee'], cur, 'Price not set')} · switched off on {switch_day:%B} 1 if unpaid.",
                            link=PLATFORM_PREFIX + "/personal")
    return switched_off
