"""CountWell Personal notifications: added when something happens (add(..., commit=False), in the same commit), or
found by sync() in the person's data with a key ("loan-overdue:12:2026-10-01") so each event notifies once."""
from datetime import date, timedelta

from flask import current_app, url_for
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (PersonalLoan as Loan, PersonalNotification as Notification, PersonalProperty as Property,
                        PersonalPropertyDocument as PropertyDocument, PersonalTransaction as Transaction)
from app.models.personal.finance import AccountType, LoanDirection
from app.models.mixins import utc_naive
from app.utils.currency import base_of
from app.utils.mail import send_email
from app.utils.timezones import personal_today

LEVELS = ("info", "success", "warning", "danger")

LOAN_SOON_DAYS = 7         # a loan due within this many days gets a heads-up (and another on the last day)
RECURRING_SOON_DAYS = 3    # a repeating transaction about to post within this many days gets a heads-up
FLAG_LOOKBACK_DAYS = 7     # unusually large transactions this recent are announced
FLAG_SCAN = 100           # how many recent transactions are checked for flags
GOAL_MILESTONES = (75, 50, 25)
PRUNE_AFTER_DAYS = 180     # read or dismissed notifications older than this are deleted
PAGE_SIZE = 50


EMAIL_MAX_PER_RUN = 5       # at most this many emails per check, so a page never waits long
EMAIL_MAX_AGE_HOURS = 24    # anything older is never emailed


# ---------- creating ----------
def _new(user, kind, title, body="", level="info", endpoint=None, key=None, business_id=None):
    return Notification(user_id=user.id, kind=kind, level=level if level in LEVELS else "info",
                        title=(title or "")[:160], body=(body or "")[:400], endpoint=endpoint, dedupe_key=key,
                        business_id=business_id)


def add(user, kind, title, body="", level="info", endpoint=None, key=None, commit=True, business_id=None):
    """Create one notification. With a key, an event the user was already told about is skipped.
    Pass commit=False to let the caller's own commit save it. Returns the notification or None."""
    if key and Notification.query.filter_by(user_id=user.id, dedupe_key=key).first():
        return None
    n = _new(user, kind, title, body, level, endpoint, key, business_id)
    
    db.session.add(n)
    
    if commit:
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return None
        deliver_pending(user)
    return n


def _their_quote(user):
    """Their favourite quote of the day for the foot of an email, or False when they have none."""
    from app.utils import quotes

    return quotes.for_person(user.id) or False


def daily_quotes(today=None):
    """The quote of the day to every Countwell Personal account that is on and has favourite quotes: a
    notification, emailed like the others. Once a day per person (the key)."""
    from app.models import PersonalUser
    from app.utils import quotes

    today = today or personal_today()
    sent = 0
    for user in PersonalUser.query.filter(PersonalUser.subscription_off.isnot(True)).order_by(PersonalUser.id).all():
        q = quotes.for_person(user.id, today)
        if not q:
            continue
        body = f"“{q['text']}”" + (f" — {q['author']}" if q["author"] else "")
        if add(user, "quote", "Quote of the day", body, endpoint="personal.journal.index", key=f"quote:{today.isoformat()}"):
            sent += 1
    return sent


# ---------- found in the data: each finder yields (key, kind, level, title, body, endpoint) ----------
def _loans(user, today):
    for l in Loan.query.filter_by(user_id=user.id):
        if l.repaid or not l.due_date:
            continue
        lent = l.direction == LoanDirection.LENT
        label = f"Loan to {l.person}" if lent else f"Loan from {l.person}"
        detail = f"{l.left:,.2f} {l.currency} {'still owed to you' if lent else 'you still owe'}"
        days = (l.due_date - today).days
        if days < 0:
            ago = f"{-days} day{'s' if days != -1 else ''} ago"
            yield (f"loan-overdue:{l.id}:{l.due_date}", "loan", "danger", f"{label} is overdue",
                   f"{detail}. It was due on {l.due_date:%b %d, %Y} ({ago}).", "personal.loans.index")
        elif days <= LOAN_SOON_DAYS:
            stage = "1d" if days <= 1 else "7d"  # one heads-up early, one on the last day
            when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
            yield (f"loan-due:{l.id}:{l.due_date}:{stage}", "loan", "warning" if days <= 1 else "info",
                   f"{label} is due {when}", f"{detail}. Due on {l.due_date:%b %d, %Y}.", "personal.loans.index")


def _accounts(accts, today):
    for a in accts:
        if a["type"] != AccountType.CREDIT.value and a["balance"] < 0:  # a credit account is meant to be negative
            yield (f"overdrawn:{a['id']}:{today:%Y-%m}", "account", "danger", f"{a['name']} is below zero",
                   f"The balance is {a['balance']:,.2f} {a['currency']}.", "personal.accounts.index")


def _goal(user, s):
    from app.routes.personal.goals.services import active_goal
    g = active_goal(user)
    if not g or not s["has_goal"]:
        return
    if s["reached"]:
        yield (f"goal-reached:{g.id}", "goal", "success", "You reached your goal",
               "Mark it complete on the Goal page and set your next one.", "personal.goals.index")
        return
    for m in GOAL_MILESTONES:  # only the highest milestone crossed, so nobody gets 25, 50 and 75 in one go
        if s["pct"] >= m:
            yield (f"goal-pct:{g.id}:{m}", "goal", "info", f"You are {m}% of the way to your goal",
                   f"Goal: {g.amount:,.0f} {base_of(user)}.", "personal.goals.index")
            break


def _flags(user, s, today):
    """The red and blue flags of the transactions page, announced while they are recent."""
    from app.routes.personal.transactions.services import all_tx, flag_transactions
    since = today - timedelta(days=FLAG_LOOKBACK_DAYS)
    for r in flag_transactions(user, all_tx(user, limit=FLAG_SCAN), s):
        if not r["flag"] or not since <= date.fromisoformat(r["date"]) <= today:
            continue
        amount = f"{abs(r['amount']):,.2f} {r['currency']}"
        red = r["flag"] == "red"
        yield (f"flag:{r['id']}", "transaction", "warning" if red else "success",
               f"{'Large expense' if red else 'Large income'}: {r['note']}",
               f"{amount} on {r['account']}. {r['flag_note']}", "personal.transactions.index")


def _recurring(user, today):
    from app.routes.personal.transactions.services import next_date, series_day
    for t in Transaction.query.filter_by(user_id=user.id, is_recurring=True):
        if t.recur_freq is None:
            continue
        nxt = next_date(t.date, t.recur_freq, series_day(t))
        days = (nxt - today).days
        if 1 <= days <= RECURRING_SOON_DAYS:
            income = t.amount > 0
            when = "tomorrow" if days == 1 else f"in {days} days"
            yield (f"recur-soon:{t.id}:{nxt}", "recurring", "info",
                   f"{t.note} {'arrives' if income else 'is charged'} {when}",
                   f"{abs(t.amount):,.2f} {t.account.currency} on {nxt:%b %d, %Y}.", "personal.transactions.index")


def _properties(user):
    have = {pid for (pid,) in db.session.query(PropertyDocument.property_id)
            .filter(PropertyDocument.user_id == user.id)}
    for p in Property.query.filter_by(user_id=user.id):
        if p.id not in have:
            yield (f"prop-doc:{p.id}", "property", "info", f"Add proof of purchase for {p.location}",
                   "Upload a PDF so the paperwork lives with the property.", "personal.properties.index")

def _heir(user):
    if not user.heir_email:
        yield ("heir-missing", "heir", "info", "Add an heir contact",
               "Tell us who to reach if your account stays unopened for 2 years.",
               "personal.settings.index")


def sync(user):
    """Create a notification for everything noteworthy that has not been announced yet."""
    from app.routes.personal.dashboard.services import summary   # the other pages' services import this module
    today = personal_today(user)
    s = summary(user)
    found = [*_loans(user, today), *_accounts(s["accts"], today), *_goal(user, s),
             *_flags(user, s, today), *_recurring(user, today), *_properties(user), *_heir(user)]

    keys = [f[0] for f in found]
    seen = ({k for (k,) in db.session.query(Notification.dedupe_key)
             .filter(Notification.user_id == user.id, Notification.dedupe_key.in_(keys))} if keys else set())
    for key, kind, level, title, body, endpoint in found:
        if key not in seen:
            seen.add(key)
            db.session.add(_new(user, kind, title, body, level, endpoint, key))

    cutoff = utc_naive() - timedelta(days=PRUNE_AFTER_DAYS)
    Notification.query.filter(
        Notification.user_id == user.id, Notification.created_at < cutoff,
        db.or_(Notification.read_at.isnot(None), Notification.dismissed_at.isnot(None)),
    ).delete(synchronize_session=False)
    try:
        db.session.commit()
    except IntegrityError:  # two tabs synced at once; the other one already saved these
        db.session.rollback()


def refresh(user):
    """sync() that can never break the page it runs on."""
    try:
        sync(user)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Could not refresh notifications")
    deliver_pending(user)


# ---------- reading and managing ----------
def _visible(user):
    return Notification.query.filter(Notification.user_id == user.id, Notification.dismissed_at.is_(None))


def unread_count(user):
    return _visible(user).filter(Notification.read_at.is_(None)).count()


def feed(user, unread_only=False, limit=PAGE_SIZE):
    """(notifications newest first, how many match in total)."""
    q = _visible(user)
    if unread_only:
        q = q.filter(Notification.read_at.is_(None))
    return q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).all(), q.count()


def get(user, nid):
    return _visible(user).filter(Notification.id == nid).first()


def set_read(user, nid, read=True):
    n = get(user, nid)
    if n is None:
        return False
    n.read_at = utc_naive() if read else None
    db.session.commit()
    return True


def mark_all_read(user):
    _visible(user).filter(Notification.read_at.is_(None)).update(
        {"read_at": utc_naive()}, synchronize_session=False)
    db.session.commit()


def dismiss(user, nid):
    n = get(user, nid)
    if n is None:
        return False
    n.dismissed_at = utc_naive()
    if n.read_at is None:
        n.read_at = n.dismissed_at
    db.session.commit()
    return True


def dismiss_all(user):
    now = utc_naive()
    _visible(user).update({"dismissed_at": now, "read_at": db.func.coalesce(Notification.read_at, now)},
                          synchronize_session=False)
    db.session.commit()


def latest_id(user):
    return db.session.query(db.func.coalesce(db.func.max(Notification.id), 0)).filter(
        Notification.user_id == user.id).scalar()


def newer_than(user, after_id, limit=5):
    """Unread notifications created after after_id, oldest first."""
    return (_visible(user).filter(Notification.id > after_id, Notification.read_at.is_(None))
            .order_by(Notification.id.asc()).limit(limit).all())


def _sender(n):
    """The business a notification comes from (its email then shows the business's name and logo), or None."""
    if not getattr(n, "business_id", None):
        return None
    from app.models import Business

    return db.session.get(Business, n.business_id)


def _open_link(user, n):
    """The notification's address on the website. Outside a request (the daily job, or the business sending money
    to an owner) there is no address to build from: the site's APP_URL is used, as the daily job does (app/cli.py)."""
    from flask import has_request_context

    def build():
        return url_for("personal.notifications.open_notification", person=user.username, nid=n.id, _external=True)

    if has_request_context():
        return build()
    with current_app.test_request_context(base_url=current_app.config.get("APP_URL") or "http://localhost"):
        return build()


def deliver_pending(user):
    """Email every notification that has not been emailed yet. Never raises."""
    if not user.email or not getattr(user, "email_notifications", True):
        return
    try:
        cutoff = utc_naive() - timedelta(hours=EMAIL_MAX_AGE_HOURS)
        pending = (Notification.query
                   .filter(Notification.user_id == user.id, Notification.emailed_at.is_(None),
                           Notification.dismissed_at.is_(None), Notification.created_at >= cutoff)
                   .order_by(Notification.id.asc()).limit(EMAIL_MAX_PER_RUN).all())
        for n in pending:
            # claim it first: if two tabs run at once, only one of them gets to send
            claimed = (Notification.query.filter(Notification.id == n.id, Notification.emailed_at.is_(None))
                       .update({"emailed_at": utc_naive()}, synchronize_session=False))
            db.session.commit()
            if not claimed:
                continue
            # (sent from a daily job too, where nobody is signed in: the username is given here)
            link = _open_link(user, n) if n.endpoint and user.username else None
            business = _sender(n)
            try:
                sent = send_email(user.email, n.title if business else f"CountWell Personal: {n.title}",
                                  business=business, tone=n.level, title=n.title,
                                  intro=n.body or None, button=("Open CountWell Personal", link) if link and n.kind != "quote" else None,
                                  note="You get this email because it is in your CountWell Personal notifications.",
                                  footer_quote=_their_quote(user) if n.kind != "quote" else False)["sent"]     # the quote email: no second quote below
            except Exception:
                current_app.logger.exception("Could not email notification %s", n.id)
                sent = False
            if sent is False:  # not handed to the mail server: give it back to try again later, and stop for now
                Notification.query.filter_by(id=n.id).update({"emailed_at": None}, synchronize_session=False)
                db.session.commit()
                break
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Could not deliver notification emails")