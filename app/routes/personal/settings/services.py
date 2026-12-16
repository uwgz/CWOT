"""Settings rules: profile photo, name, base currency, heir, password, email, deleting the account, and the
inactivity check (warn a person who stops logging in, then tell their heir)."""
import re
import time
from datetime import timedelta

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import PersonalGoal as Goal, PersonalProfilePhoto as ProfilePhoto, PersonalSetting as Setting
from app.models import PersonalUser as User
from app.models.mixins import utc_naive
from app.models.personal.user import COUNTRIES
from app.routes.personal.notifications import services as notify
from app.utils.currency import RATES, base_of
from app.utils.mail import send_email
from config import PERSONAL_INVITE_DAYS, PERSONAL_PREFIX
from app.utils.money import round_to_cents   # 2 decimals, halves up (round() gives 2.675 → 2.67)

PHOTO_MAX_BYTES = 500_000      # the page shrinks photos to ~256 px first, so real ones are a few tens of KB
DIAL_CODES = {dial for _, _, dial in COUNTRIES}

# password checks here: five wrong tries lock five minutes (app/utils/ratelimit.py)
PW_MAX_TRIES, PW_LOCK_SECONDS = 5, 300

# Inactivity: after INACTIVE_DAYS without logging in, the heir gets a link to the account
INACTIVE_DAYS = 730            # 2 years
WARN_DAYS_BEFORE = 30          # the owner is warned this long before
MIN_GAP_DAYS = 14              # the heir is never emailed sooner than this after the warning


class SettingsError(ValueError):
    pass


def _confirm_password(user, raw):
    from app.utils import ratelimit

    who = ratelimit.hashed("personal-settings", user.id)
    if ratelimit.peek("password", who=who) >= PW_MAX_TRIES:
        raise SettingsError("Too many wrong passwords. Wait a few minutes and try again.")
    if user.check_password((raw or "")[:128]):
        ratelimit.forget("password", who=who)
        return
    ratelimit.hit("password", who=who)
    raise SettingsError("That password is not correct.")


def _image_type(data):
    """The image type from the file's first bytes (not from its name or what the browser claims), or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


# ---- profile -----------------------------------------------------------------------------------

def set_photo(user, file):
    """Save an uploaded profile photo (JPG, PNG or WebP). Commits."""
    data = file.read(PHOTO_MAX_BYTES + 1) if file else b""
    if not data:
        raise SettingsError("Choose a photo first.")
    if len(data) > PHOTO_MAX_BYTES:
        raise SettingsError("That photo is too large. Choose one under 500 KB.")
    mime = _image_type(data)
    if mime is None:
        raise SettingsError("Use a JPG, PNG or WebP image.")
    if user.photo:
        user.photo.data, user.photo.mime = data, mime
    else:
        db.session.add(ProfilePhoto(user_id=user.id, data=data, mime=mime))
    db.session.commit()


def remove_photo(user):
    if user.photo:
        db.session.delete(user.photo)
        db.session.commit()


def change_name(user, name):
    user.name = name
    db.session.commit()


def set_base_currency(user, code):
    """Save the base currency. Accounts, loans and properties keep their own currencies, so only the goal (a bare
    number that means "in the base currency") is converted, or it would silently change value. Returns the message."""
    if code not in RATES:
        raise SettingsError("Choose a currency from the list.")
    old = base_of(user)
    if code == old:
        return "Base currency unchanged."
    factor = RATES[code] / RATES[old]  # one unit of the old base, in the new base
    for g in Goal.query.filter_by(user_id=user.id):
        g.amount = round_to_cents(g.amount * factor)
    if user.setting:
        user.setting.base_currency = code
    else:
        db.session.add(Setting(user_id=user.id, base_currency=code))
    db.session.commit()
    return f"Base currency changed to {code} from {old}."


# ---- heir --------------------------------------------------------------------------------------

def heir_info(user):
    return {"email": user.heir_email or "", "dial": user.heir_dial or "+250", "phone": user.heir_phone or ""}


def set_heir(user, *, email, dial, phone):
    """Who to contact if the account stays unopened for 2 years. Commits."""
    digits = re.sub(r"[\s\-().]", "", phone or "")
    if email == (user.email or "").lower():
        raise SettingsError("Your heir's email must be different from your own.")
    if dial not in DIAL_CODES:
        raise SettingsError("Choose a country code.")
    if not digits.isdigit():
        raise SettingsError("The phone number can only contain digits.")
    digits = digits.lstrip("0")             # drop the local trunk zero: 0788... -> 788...
    if not 6 <= len(digits) <= 12:
        raise SettingsError("That phone number looks too short or too long.")

    changed = (user.heir_email, user.heir_dial, user.heir_phone) != (email, dial, digits)
    user.heir_email, user.heir_dial, user.heir_phone = email, dial, digits
    if changed:
        notify.add(user, "heir", "Heir contact updated",
                   f"We'll contact {email} if your account stays unopened for 2 years.",
                   level="success", endpoint="personal.settings.index",
                   key=f"heir-saved:{user.id}:{int(time.time())}", commit=False)
    db.session.commit()
    if changed:
        notify.deliver_pending(user)   # commit=False skips the email step, so send it now


# ---- password, email, delete -------------------------------------------------------------------

def change_password(user, *, current, new):
    _confirm_password(user, current)
    if new == current:
        raise SettingsError("Choose a password different from your current one.")
    user.set_password(new)  # also kills any reset link sent earlier (the links use the password)
    notify.add(user, "security", "Your password was changed",
               "If this was not you, use Forgot password on the log-in page to reset it right away.",
               level="warning", endpoint="personal.settings.index", commit=False)
    db.session.commit()


def change_email(user, *, email, password):
    """Change the sign-in email. Needs the current password. Commits."""
    if email == (user.email or "").lower():
        raise SettingsError("That is already your email.")
    _confirm_password(user, password)
    if User.query.filter(func.lower(User.email) == email, User.id != user.id).first():
        raise SettingsError("That email is already in use.")
    old = user.email
    user.email = email
    try:
        db.session.flush()
    except IntegrityError:  # someone took it between the check and now
        db.session.rollback()
        raise SettingsError("That email is already in use.")
    notify.add(user, "security", "Your email was changed",
               f"Your sign-in email changed from {old} to {email}. If this was not you, change your password right away.",
               level="warning", endpoint="personal.settings.index", commit=False)
    db.session.commit()


def billing_info(user):
    """The Billing card: the subscription (as for businesses) and invoices, newest first."""
    from flask import current_app

    from app.models import PersonalSubscriptionPayment
    from app.models.subscription import month_label
    from app.routes.platform.subscriptions import fee_currency, personal_first_month, personal_status
    from app.utils.money import fmt, price

    payments = (PersonalSubscriptionPayment.query.filter_by(personal_user_id=user.id)
                .order_by(PersonalSubscriptionPayment.paid_on.desc(), PersonalSubscriptionPayment.id.desc()).all())
    st, cur = personal_status(user, payments=payments), fee_currency()
    short = lambda d: f"{d:%b} {d.day}, {d.year}"                                       # noqa: E731
    invoices = [dict(date=short(p.paid_on), description=f"{p.plan} · {p.period_label}", amount=fmt(p.amount, p.cur, True) if p.cur else "—",
                     status="Paid") for p in payments]
    invoices.append(dict(date="—", description=f"First month · {month_label(personal_first_month(user))}",
                         amount=fmt(0, cur, True) if cur else "—", status="Free"))
    cfg = current_app.config
    # always with its currency (9.99 USD); no price or currency set yet on the platform: say to ask, never "0"
    known = bool(cur and st["fee"])
    due = fmt(st["fee"], cur, True) if known else "ask us for the price"
    return dict(plan=payments[0].plan if payments else "Monthly", status=st["label"], state=st["state"],
                fee=f"{price(st['fee'], cur, True)} a month" if known else "a monthly price (ask us)",
                runs_until=short(st["runs_until"]) if st["runs_until"] else None,
                next_payment=None if st["covers_next"] else f"{month_label(st['first_unpaid'])} · {due}",
                contact_page=True,
                contact_phone=cfg.get("CONTACT_PHONE"), invoices=invoices)


def delete_user(user, *, password, confirm):
    """Permanently delete the person and, through the model cascades, all their data (their subscription payments
    stay with the platform, see delete_account). Commits."""
    from app.routes.platform.personal.accounts import delete_account

    if (confirm or "").strip().upper() != "DELETE":
        raise SettingsError("Type DELETE to confirm.")
    _confirm_password(user, password)
    delete_account(user)


# ---- inactivity (run once a day: `flask personal-inactivity` or GET /private/cron/inactivity) ---

def note_activity(user):
    """Reset the inactivity clock, at most once a day."""
    last = user.last_active
    if last is None or (utc_naive() - last) > timedelta(days=1):
        user.last_active = utc_naive()
        user.inactivity_warned_at = None
        user.heir_notified_at = None
        db.session.commit()


def run_inactivity_check():
    """Warn people who haven't logged in for almost INACTIVE_DAYS; email their heir a link once they have.
    Using CountWell Personal resets everything (note_activity above). Returns (warned, heirs told)."""
    from app.routes.personal.auth.services import invite_link

    now = utc_naive()
    warned = told = 0
    candidates = User.query.filter(
        User.heir_email.isnot(None), User.heir_email != "", User.heir_notified_at.is_(None),
        User.last_active < now - timedelta(days=INACTIVE_DAYS - WARN_DAYS_BEFORE)).all()
    for u in candidates:
        idle = now - u.last_active
        try:
            if u.inactivity_warned_at is None:
                send_email(u.email, "CountWell Personal: your account has been inactive", wait=True, tone="warning",
                           title="Are you still there?",
                           intro=f"You haven't opened CountWell Personal in a long time. In about "
                                 f"{INACTIVE_DAYS - idle.days} days your heir will be emailed a link to your account.",
                           paragraphs=["To cancel this, just log in."],
                           button=("Log in", PERSONAL_PREFIX + "/login"))
                u.inactivity_warned_at = now
                warned += 1
            elif idle >= timedelta(days=INACTIVE_DAYS) and now - u.inactivity_warned_at >= timedelta(days=MIN_GAP_DAYS):
                send_email(u.heir_email, f"CountWell Personal: access to {u.name}'s account", wait=True, tone="security",
                           title=f"Access to {u.name}'s account",
                           intro=f"{u.name} named you as their heir on CountWell Personal. Their account has been unused "
                                 "for 2 years.",
                           rows=[("Sign in with", u.email, True)],
                           paragraphs=["Use the button to set a new password and open the account. "
                                       f"The link works for {PERSONAL_INVITE_DAYS} days, once."],
                           button=("Set a new password", invite_link(u)))
                u.heir_notified_at = now
                told += 1
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Inactivity check failed for personal user %s", u.id)
    return warned, told
