"""Notifications, and an email for the important ones: low stock, return on investment, salaries to pay, salary
paid, account emails, business switched off or on, "has seen your sale", the quote of the day. Every email to an
account holder is also a notification (passwords and links only by email). Deleted ones are hidden, not removed."""

from app.extensions import db
from app.models import Business, Employee, Notification, Product, Role, StockMovement, Transaction, User
from app.models.mixins import utcnow
from app.models.business.payroll import period_key, period_label
from app.utils.mail import send_email
from app.utils.tenant import for_business
from app.utils.money import fmt
from config import BUSINESS_PREFIX
from app.utils.timezones import business_today

PAYROLL_REMINDER_DAY = 25    # from this day of the month, remind admins about unpaid salaries
ROI_MILESTONES = (25, 50, 75, 100)   # % of the owner's investment earned back as profit

# Links inside alerts are plain paths, so alerts can also be created outside a web request (e.g. `flask` commands)
LINKS = {k: BUSINESS_PREFIX + v for k, v in {
    "stock": "/stock/", "employees": "/employees/", "finance": "/finance/", "notifications": "/notifications/",
    "documents": "/documents/", "workreports": "/work-reports/", "rentals": "/stock/#rentals", "notes": "/notes/",
    "login": "/login", "password": "/account/password"}.items()}


def notify(business_id, users, *, kind, key, title, body=None, link=None, email=None):
    """One notification per person, skipping anyone who already has this key. Returns how many were new.
    email: None, or a dict for app.utils.mail.render_email (plus "subject") to email each new person."""
    created, footer, business = 0, None, None
    from app.utils.branch_access import with_branch
    link = with_branch(link, business_id)          # opens in the right branch, whichever one the person is in
    for user in users:
        if user is None or Notification.query.filter_by(user_id=user.id, key=key).first():
            continue
        db.session.add(Notification(business_id=business_id, user_id=user.id, kind=kind, key=key[:80],
                                    title=title[:160], body=(body or "")[:400] or None, link=link))
        created += 1
        if email is not None and user.email:
            content = {"title": title, "intro": body, "button": ("Open", link) if link else None}
            content.update(email)
            if "footer_quote" not in content:              # the business's own quote of the day, if it has quotes
                if footer is None:
                    from app.utils.quotes import for_business as todays_quote
                    footer = todays_quote(business_id) or False
                content["footer_quote"] = footer
            if business is None:
                business = db.session.get(Business, business_id)
            content.setdefault("business", business.company if business is not None else None)   # its name and logo
            subject = content.pop("subject", None) or content["title"]
            if content["business"] is None:                   # CountWellOne's own email (billing): its name
                subject = subject if subject.startswith("CountWellOne") else f"CountWellOne: {subject}"
            else:
                if subject.startswith("CountWellOne: "):    # the business's name in its place
                    subject = subject[len("CountWellOne: "):]
                subject = subject if subject.startswith(business.name) else f"{business.name}: {subject}"
            send_email(user.email, subject, **content)       # content may hold wait=True
    if created:
        db.session.flush()
    return created


def _stamp():
    """Unique part for keys of alerts that can happen many times (each password reset …)."""
    return utcnow().strftime("%Y%m%d%H%M%S%f")


def people_with_role(business_id, min_role):
    return [u for u in for_business(User, business_id).filter(User.is_active_account.is_(True)) if u.has_role(min_role)]


def unread_notifications(user):
    return Notification.query.filter_by(user_id=user.id, read_at=None, deleted_at=None).count()


def delete_notifications(user, note_id=None):
    """Hide one notification (or every read one). The row stays, so the same alert isn't raised again."""
    q = Notification.query.filter_by(user_id=user.id, deleted_at=None)
    q = q.filter_by(id=note_id) if note_id else q.filter(Notification.read_at.isnot(None))
    now = utcnow()
    return q.update({Notification.deleted_at: now, Notification.read_at: db.func.coalesce(Notification.read_at, now)},
                    synchronize_session=False)


def mark_all_read(user):
    (Notification.query.filter_by(user_id=user.id, read_at=None, deleted_at=None)
     .update({Notification.read_at: utcnow()}, synchronize_session=False))


def salary_paid_alert(payment, currency, paid_to=None):
    """Tell the employee their salary was paid: notification (if they can sign in) and email — how much, for which
    month, what is left, and where it was sent (paid_to: "MoMo •••• 9980", never the whole number)."""
    employee = db.session.get(Employee, payment.employee_id)
    if employee is None:
        return
    d = payment.paid_on
    from app.routes.business.finance.services import salary_paid_so_far

    agreed = employee.salary or 0
    so_far = salary_paid_so_far(payment.business_id, employee.id, payment.period)   # this payment included
    left = max(0, agreed - so_far)
    month = payment.period_label
    if left:
        title = f"Part of your {month} salary was paid"
        intro = (f"Hi {employee.first_name}, {fmt(payment.net, currency, True)} was paid to you for {month}. "
                 f"{fmt(left, currency, True)} of your salary for that month is still to be paid.")
    else:
        title = f"Your {month} salary is fully paid"
        intro = (f"Hi {employee.first_name}, {fmt(payment.net, currency, True)} was paid to you for {month}. "
                 f"Your salary for that month is now fully paid.")
    rows = [("Month", month), ("Paid now", f"{fmt(payment.basic, currency, True)}")]
    if payment.bonus:
        rows.append(("Bonus", f"{fmt(payment.bonus, currency, True)}"))
    rows += [("Total received now", f"{fmt(payment.net, currency, True)}"), ("Paid on", f"{d:%B} {d.day}, {d.year}")]
    if paid_to:
        rows.append(("Sent to", paid_to))
    rows += [
             ("Monthly salary", f"{fmt(agreed, currency, True)}"),
             (f"Paid so far for {month}", f"{fmt(so_far, currency, True)}"),
             ("Still to be paid", f"{fmt(left, currency, True)}" if left else "Nothing: fully paid ✓")]
    email = {"subject": title[0].lower() + title[1:], "tone": "success", "intro": intro, "rows": rows, "button": None}
    body = (f"{fmt(payment.net, currency, True)} on {d:%b} {d.day}" + (f" to {paid_to}" if paid_to else "") + " · "
            + (f"{fmt(left, currency, True)} still to be paid" if left else "fully paid"))
    user = db.session.get(User, employee.user_id) if employee.user_id else None
    if user is not None:
        if not user.email and employee.email:
            user.email = employee.email
        notify(payment.business_id, [user], kind="salary", key=f"salary:{payment.id}", title=title, body=body, email=email)
    elif employee.email:                     # no sign-in account: email only
        business = db.session.get(Business, payment.business_id)
        content = dict(email, title=title, business=business)
        subject = f"{business.name}: " + content.pop("subject")
        send_email(employee.email, subject, **content)


def welcome_alert(user, password, *, by_platform=False):
    """A new account: sign-in details by email; a welcome notification (without the password)."""
    business = user.business
    title = f"Welcome to {business.name}" if not by_platform else f"{business.name} is ready"
    intro = (f"Hi {user.first_name}, {business.name} is ready and you are its administrator. "
             f"Its currency is set to {business.currency}: first confirm it (or change it) in Settings — once anything "
             "is recorded it can't be changed. Then add your team, your stock and start recording sales."
             if by_platform else
             f"Hi {user.first_name}, your account at {business.name} is ready. Use these details to sign in.")
    notify(business.id, [user], kind="account", key=f"welcome:{user.id}", title=title,
           body="Your account is ready. Keep your password private.", link=LINKS["notifications"],
           email={"subject": "your sign-in details", "tone": "welcome", "intro": intro, "wait": True,
                  "rows": [("Business username", business.username, True), ("Your username", user.username, True),
                           ("Temporary password", password, True), ("Access level", user.role_label)]
                          + ([("Currency", f"{business.currency} — confirm it in Settings")] if by_platform else []),
                  "button": ("Sign in", LINKS["login"]),
                  "note": "The temporary password works once: you'll choose your own the first time you sign in. "
                          "If you didn't expect this email, you can ignore it."})


def new_password_alert(user, password, by):
    """Someone (an administrator, or the platform) gave this person a new temporary password."""
    business = user.business
    notify(business.id, [user], kind="account", key=f"temp-password:{user.id}:{_stamp()}",
           title="You have a new temporary password", body=f"Set by {by}. It was sent to your email.",
           email={"subject": "your new temporary password", "tone": "security", "wait": True,
                  "intro": f"Hi {user.first_name}, {by} gave you a new temporary password for {business.name}. "
                           "Your old password no longer works.",
                  "rows": [("Business username", business.username, True), ("Your username", user.username, True),
                           ("Temporary password", password, True)],
                  "button": ("Sign in", LINKS["login"]),
                  "note": "You'll choose your own password when you sign in. If you didn't ask for this, tell your administrator."})


def password_changed_alert(user, how="You changed your password"):
    notify(user.business_id, [user], kind="account", key=f"password-changed:{user.id}:{_stamp()}",
           title="Your password was changed", body=how + ".",
           email={"subject": "your password was changed", "tone": "security",
                  "intro": f"Hi {user.first_name}, {how[0].lower() + how[1:]} for {user.business.name}.",
                  "paragraphs": ["If this wasn't you, reset your password straight away from the sign-in page "
                                 "and tell your administrator."],
                  "button": ("Sign in", LINKS["login"])})


def reset_link_alert(user, link, minutes):
    """'Forgot password?': the link goes by email only; the notification just records that it was asked for."""
    notify(user.business_id, [user], kind="account", key=f"reset-request:{user.id}:{_stamp()}",
           title="A password reset was requested", body="A link to choose a new password was sent to your email.",
           email={"subject": "reset your password", "tone": "security", "wait": True,
                  "intro": f"Hi {user.first_name}, someone asked to reset the password of {user.username} at {user.business.name}.",
                  "paragraphs": [f"Click the button to choose a new password. The link works for {minutes} minutes, once."],
                  "button": ("Choose a new password", link),
                  "note": "If you didn't ask for this, ignore this email — your password stays the same."})


def business_status_alert(business):
    """The platform switched the business off (or back on): tell its administrators."""
    admins = [u for u in for_business(User, business.id) if u.role == Role.ADMIN]
    on = business.is_active
    title = f"{business.name} is switched back on" if on else f"{business.name} has been switched off"
    notify(business.id, admins, kind="account", key=f"business-{'on' if on else 'off'}:{_stamp()}", title=title,
           body="Everyone can sign in again." if on else "Nobody can sign in until it is switched back on. Your data is kept.",
           email={"tone": "success" if on else "danger", "wait": True,
                  "intro": ("Your business was switched back on. Everyone can sign in again."
                            if on else "Your business was switched off. Nobody at "
                            f"{business.name} can sign in until it is switched back on. All your data is kept."),
                  "paragraphs": [] if on else ["If you think this is a mistake, reply to this email."],
                  "button": ("Sign in", LINKS["login"]) if on else None})


def roi_status(business_id):
    """(invested, profit_so_far, percent) — percent is None when no owner investment is recorded."""
    from app.routes.business.finance.profit import profit_summary

    invested = (for_business(Transaction, business_id).filter(Transaction.kind == "fin_in",
                                                              Transaction.category == "Owner investment")
                .with_entities(db.func.coalesce(db.func.sum(Transaction.amount), 0)).scalar() or 0)
    profit = profit_summary(business_id)["net"]
    return int(invested), int(profit), (profit * 100 / invested if invested > 0 else None)


def sync_alerts(business_id, today=None):
    """Alerts that need attention now (low stock, unpaid salaries, return on investment). Each has a key, so it is
    created once; called after every sale, purchase and money entry."""
    today = today or business_today()
    business = db.session.get(Business, business_id)
    currency = business.currency if business else "RWF"
    managers = people_with_role(business_id, Role.MANAGER)
    admins = [u for u in managers if u.has_role(Role.ADMIN)]

    # Low stock — one alert per product per restock (a new purchase starts a new cycle)
    for p in for_business(Product, business_id).filter_by(is_active=True):
        if not p.is_low:
            continue
        last_buy = (StockMovement.query.filter(StockMovement.product_id == p.id, StockMovement.quantity > 0)
                    .order_by(StockMovement.id.desc()).first())
        key, title = f"stock:{p.id}:{last_buy.id if last_buy else 0}", f"{p.name} is running low"
        body = f"{p.quantity:,} left · minimum {p.min_level:,}"
        notify(business_id, [u for u in managers if not u.has_role(Role.ADMIN)], kind="stock", key=key, title=title,
               body=body, link=LINKS["stock"])
        notify(business_id, admins, kind="stock", key=key, title=title, body=body, link=LINKS["stock"],
               email={"subject": f"{p.name} needs buying", "tone": "warning",
                      "intro": f"Only {p.quantity:,} {p.name} left — below the minimum of {p.min_level:,}. Time to buy more.",
                      "rows": [("In stock", f"{p.quantity:,}"), ("Minimum level", f"{p.min_level:,}"),
                               ("Last cost per item", f"{fmt(p.unit_cost, currency, True)}")],
                      "button": ("Open Stock", LINKS["stock"])})

    # Salaries still to pay near the end of the month
    if today.day >= PAYROLL_REMINDER_DAY and admins:
        period = period_key(today)
        from app.routes.business.finance.services import fully_paid
        paid = fully_paid(business_id, period)                 # a part paid still counts as to pay
        unpaid = [e for e in for_business(Employee, business_id).filter(Employee.status != "left") if e.id not in paid]
        if unpaid:
            names = ", ".join(e.full_name for e in unpaid[:3]) + (f" and {len(unpaid) - 3} more" if len(unpaid) > 3 else "")
            notify(business_id, admins, kind="payroll", key=f"payroll:{period}",
                   title=f"{len(unpaid)} salar{'y' if len(unpaid) == 1 else 'ies'} still to pay for {period_label(period)}",
                   body=names, link=LINKS["employees"])

    # Return on investment: how much of the owner's money has come back as profit
    if admins:
        invested, profit, pct = roi_status(business_id)
        for m in ROI_MILESTONES:
            if pct is None or pct < m:
                break
            notify(business_id, admins, kind="roi", key=f"roi:{m}", title=f"You've earned back {m}% of the money invested",
                   body=f"Profit so far {fmt(profit, currency, True)} · invested {fmt(invested, currency, True)}", link=LINKS["finance"],
                   email={"subject": f"{m}% return on investment reached", "tone": "success",
                          "intro": (f"{business.name} has made {fmt(profit, currency, True)} in profit since it started — "
                                    + ("all of" if m == 100 else f"{m}% of") + f" the {fmt(invested, currency, True)} invested."
                                    + (" The investment has paid for itself." if m == 100 else "")),
                          "rows": [("Invested", f"{fmt(invested, currency, True)}"), ("Profit so far", f"{fmt(profit, currency, True)}"),
                                   ("Return on investment", f"{pct:.0f}%")],
                          "button": ("Open Finance", LINKS["finance"])})


def daily_quote_alerts(today=None):
    """The quote of the day to every business that is on and every Personal account with quotes of their own
    (notification + email; the key holds the date, so once a day). Returns how many got it."""
    from app.utils import quotes

    today = today or business_today()
    key = f"quote:{today.isoformat()}"
    sent = 0
    for business in Business.query.filter(Business.is_active.is_(True)).all():
        q = quotes.for_business(business.id, today)
        if not q:
            continue
        line = f"“{q['text']}”" + (f" — {q['author']}" if q["author"] else "")
        email = {"subject": f"Quote of the day · {today:%A, %B} {today.day}", "title": "Quote of the day",
                 "intro": f"“{q['text']}”", "paragraphs": [f"— {q['author']}"] if q["author"] else [], "badge": "Daily",
                 "button": None, "footer_quote": False,
                 "note": None}
        people = for_business(User, business.id).filter(User.is_active_account.is_(True)).all()
        sent += notify(business.id, people, kind="quote", key=key, title="Quote of the day", body=line,
                       link=LINKS["notes"], email=email)
    db.session.commit()
    from app.routes.personal.notifications.services import daily_quotes as personal_quotes

    return sent + personal_quotes(today)
