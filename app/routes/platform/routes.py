"""Platform administration: businesses, subscriptions, notifications. Its own sign-in; never shows a business's
money."""
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import abort, current_app, flash, g, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import (Business, Employee, FeaturePayment, PersonalSubscriptionPayment, PersonalUser, PlatformAdmin, PlatformNotification, Role,
                        SubscriptionPayment, User)
from app.models.mixins import utcnow
from app.models.subscription import METHODS, add_months, month_key, month_label
from app.routes.business.employees.routes import suggest_username
from app.routes.business.notifications.services import business_status_alert, new_password_alert, welcome_alert
from app.routes.platform import bp
from app.routes.business.auth.forms import CodeForm, ForgotPasswordForm, ResetPasswordForm
from app.routes.platform.business.accounts import delete_business
from app.routes.platform.forms import DeleteBusinessForm, NewBusinessForm, PaymentForm, PlatformLoginForm, PlatformPasswordForm
from app.routes.platform.subscriptions import (PLANS, SubscriptionError, check_currency, check_once_a_day, missing_price, default_fee, default_personal_fee, prices_missing,
                                              delete_payment, delete_personal_payment, fee_currency, glimpse, personal_status,
                                              record_payment, record_personal_payment, set_personal_switched_off, status)
from app.utils import login_code
from app.utils.mail import results as mail_results, send_email
from app.utils.money import decimals, fmt, major_number, price
from app.utils.refs import business_or_404
from app.utils.security import cron_allowed, generate_temp_password, safe_next_url, slow_no_account
from app.utils.tokens import make_reset_token, read_reset_token
from app.utils.security import current_link
from app.utils import money
from config import PLATFORM_PREFIX

SESSION_KEY = "platform_admin_id"


def platform_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        admin = db.session.get(PlatformAdmin, session.get(SESSION_KEY) or 0)
        if admin is None:
            session.pop(SESSION_KEY, None)
            return redirect(url_for("platform.login", next=request.path))
        g.platform_admin = admin
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    form = PlatformLoginForm()
    if form.validate_on_submit():
        cfg, now = current_app.config, datetime.now(timezone.utc)
        if PlatformAdmin.query.count() == 0:      # first start: create the account from the settings
            PlatformAdmin.ensure(cfg.get("PLATFORM_ADMIN_EMAIL"), cfg.get("PLATFORM_ADMIN_PASSWORD"))
        admin = PlatformAdmin.query.filter_by(email=form.email.data.lower()).first()
        if admin and admin.is_locked(now):
            form.password.errors.append("Too many wrong attempts. Try again in a few minutes.")
        elif admin and admin.check_password(form.password.data):
            # The right password is not enough: a 6-digit code goes to the administrator's email first
            admin.failed_logins, admin.locked_until = 0, None
            db.session.commit()
            try:
                shown = login_code.send("platform", admin, safe_next_url(request.args.get("next")))
            except login_code.LoginCodeError as e:
                form.password.errors.append(str(e))
            else:
                if shown:
                    flash(shown, "info")
                return redirect(url_for("platform.code"))
        else:
            if admin is None:
                slow_no_account(form.password.data)
            if admin:
                admin.failed_logins += 1
                if admin.failed_logins >= cfg["MAX_FAILED_LOGINS"]:
                    admin.locked_until = now + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
                    admin.failed_logins = 0
            db.session.commit()
            form.password.errors.append("Wrong email or password.")
    return render_template("platform/login.html", form=form)


def _code_admin():
    row = login_code.pending("platform")
    return db.session.get(PlatformAdmin, row.account_id) if row else None


@bp.route("/login/code", methods=["GET", "POST"])
def code():
    admin = _code_admin()
    if admin is None:
        flash("Sign in again to get a new code.", "info")
        return redirect(url_for("platform.login"))
    form, error = CodeForm(), None
    if form.validate_on_submit():
        try:
            _, next_url = login_code.check("platform", form.code.data)
        except login_code.LoginCodeError as e:
            error = str(e)
            if login_code.pending("platform") is None:
                flash(error, "error")
                return redirect(url_for("platform.login"))
        else:
            admin.last_login_at = datetime.now(timezone.utc)
            db.session.commit()
            session.clear()                       # never mixed with a business sign-in
            session[SESSION_KEY] = admin.id
            session.permanent = True
            return redirect(safe_next_url(next_url) or url_for("platform.index"))
    return render_template("auth/code.html", form=form, error=error, email=login_code.masked(admin.email), platform=True,
                           shown_code=None, resend_url=url_for("platform.resend_code"),
                           back_url=url_for("platform.login"), step=None, page_title="Enter your code")


@bp.route("/login/code/resend", methods=["POST"])
def resend_code():
    admin = _code_admin()
    if admin is None:
        return redirect(url_for("platform.login"))
    try:
        flash(login_code.resend("platform", admin), "info")
    except login_code.LoginCodeError as e:
        flash(str(e), "error")
    return redirect(url_for("platform.code"))


@bp.route("/cron/subscriptions")
def cron_subscriptions():
    """Daily cron (Vercel): switch off unpaid businesses, send reminders and the quote of the day. Needs
    "Authorization: Bearer <CRON_SECRET>"; without CRON_SECRET the first page of the day does it."""
    from app.routes.platform.subscriptions import check_subscriptions

    if not cron_allowed(request):
        return "", 404
    from app.routes.business.notifications.services import daily_quote_alerts
    from app.routes.platform.subscriptions import claim_day

    claim_day()                                     # so the first page opened today doesn't do it again
    from app.routes.business.reports.weekly import prepare_all

    weekly = prepare_all()                          # Reports → Weekly: the week that ended on Saturday
    people = []
    off = check_subscriptions(personal_out=people)
    db.session.commit()
    quotes = daily_quote_alerts() if current_app.config.get("DAILY_QUOTES", True) else 0   # once a day, everyone
    db.session.commit()
    from app.utils import blobstore

    try:                                            # files deleted or replaced yesterday leave Vercel Blob
        removed = blobstore.cleanup()
    except Exception:  # noqa: BLE001 — never let the clean-up stop the daily jobs
        current_app.logger.exception("Vercel Blob clean-up failed")
        removed = None
    from app.routes.platform.subscriptions import daily_tidy

    daily_tidy(current_app)
    from app.utils import fx

    try:                                            # today's exchange rates for CountWell Personal (here only: a
        rates = fx.refresh(current_app)             # scheduler waits for it, a person never does)
    except Exception:  # noqa: BLE001 — never let the rates stop the daily jobs
        db.session.rollback()
        current_app.logger.warning("Exchange rates not refreshed", exc_info=True)
        rates = 0
    return {"ok": True, "rates_saved": rates, "switched_off": [b.username for b in off], "personal_switched_off": len(people),
            "quotes_sent": quotes, "files_removed": removed, "weekly_reports": weekly}


@bp.route("/cron/reports")
def cron_reports():
    """For a scheduler, every hour: the work-report reminders, sent at 10 PM in each person's time zone.
    Needs "Authorization: Bearer <CRON_SECRET>"."""
    if not cron_allowed(request):
        return "", 404
    from app.routes.business.workreports.services import send_reminders

    return {"ok": True, "reminders_sent": send_reminders()}


@bp.route("/logout", methods=["POST"])
def logout():
    session.pop(SESSION_KEY, None)
    flash("Signed out of the platform", "success")
    return redirect(url_for("platform.login"))


@bp.before_app_request
def _daily_subscription_check():
    """Once a day: switch off businesses whose month isn't paid, send reminders (see subscriptions.py)."""
    if request.endpoint != "static":
        app = current_app._get_current_object()
        check_once_a_day(app)
        if app.config.get("REPORT_REMINDERS", True) and not app.config.get("TESTING"):
            from app.routes.business.workreports.services import maybe_send_reminders
            maybe_send_reminders(app)


def _payment_form(fresh=True, business=None):
    form = PaymentForm(formdata=None) if fresh else PaymentForm()
    businesses = Business.query.filter(Business.parent_id.is_(None)).order_by(Business.name).all()
    people = PersonalUser.query.order_by(PersonalUser.name).all()
    # Businesses by username, CountWell Personal accounts as "p<id>"
    form.business.choices = ([("", "Select who paid")] + [(b.username, f"{b.name} · {b.username}") for b in businesses]
                             + [(f"p{u.id}", f"{u.name} · Personal") for u in people])
    this = month_key(date.today())
    form.start_month.choices = [(k, month_label(k)) for k in (add_months(this, i) for i in range(-2, 25))]
    form.months.choices = PLANS
    form.method.choices = [(m, m) for m in METHODS]
    if fresh:
        form.business.data = (business if isinstance(business, str) else business.username) if business else ""
        form.months.data, form.method.data = 1, "Cash"
    return form


def _delete_form():
    return DeleteBusinessForm(formdata=None)


def _shared(**extra):
    """What every platform page needs: header counts and the pop-ups."""
    unread = PlatformNotification.query.filter_by(read_at=None, deleted_at=None).count()
    businesses = Business.query.filter(Business.parent_id.is_(None)).order_by(Business.name).all()
    payments = SubscriptionPayment.query.all()
    by_business = {}
    for p in payments:
        by_business.setdefault(p.business_id, []).append(p)
    statuses = {b.id: status(b, payments=by_business.get(b.id, [])) for b in businesses}
    cur = fee_currency()
    # (the pop-up works in normal units: 10.5, not 1050 cents)
    pay_json = {b.username: {"name": b.name, "fee": major_number(statuses[b.id]["fee"], cur), "first": statuses[b.id]["first_unpaid"],
                       "covered": sorted(statuses[b.id]["months"]), "currency": cur} for b in businesses}
    # CountWell Personal accounts pay too (same rules)
    people = PersonalUser.query.order_by(PersonalUser.name).all()
    by_person = {}
    for p in PersonalSubscriptionPayment.query.all():
        by_person.setdefault(p.personal_user_id, []).append(p)
    person_statuses = {u.id: personal_status(u, payments=by_person.get(u.id, [])) for u in people}
    pay_json.update({f"p{u.id}": {"name": u.name, "fee": major_number(person_statuses[u.id]["fee"], cur), "first": person_statuses[u.id]["first_unpaid"],
                                  "covered": sorted(person_statuses[u.id]["months"]), "currency": cur} for u in people})
    ctx = {"admin": g.platform_admin, "unread": unread, "businesses": businesses, "statuses": statuses,
           "personal_people": people, "person_statuses": person_statuses, "payments_by_person": by_person, "fee_cur": cur,
           "fee_decimals": decimals(cur),
           "payments_by_business": by_business, "pay_json": pay_json,
           "payment_form": extra.pop("payment_form", None) or _payment_form(),
           "form": extra.pop("form", None) or NewBusinessForm(formdata=None),
           "password_form": extra.pop("password_form", None) or PlatformPasswordForm(formdata=None),
           "open_modal": None, "credentials": None, "default_fee": default_fee(), "prices_missing": prices_missing(),
           # why a business or a personal account can't be created yet (None: it can)
           "cannot_create": {"business": missing_price("business"), "personal": missing_price("personal")},
           "delete_form": extra.pop("delete_form", None) or _delete_form(), "delete_target": extra.pop("delete_target", None)}
    ctx.update(extra)
    return ctx


def _by_currency(amounts):
    """[(minor, currency)] → (the total in today's currency, 'also 12.50 USD' for those received in another one).
    Amounts in different currencies are never added together."""
    cur, totals = fee_currency(), {}
    if not cur:                                  # no currency yet: the amounts can't be read, so no total
        return 0, ""
    for minor, c in amounts:
        totals[c] = totals.get(c, 0) + minor
    others = ", ".join(fmt(v, c, True) for c, v in sorted(totals.items()) if c != cur and c and v)
    return totals.get(cur, 0), (f"also {others} before the currency changed" if others else "")


def _collected(since):
    """Subscription money received since a date (businesses, CountWell Personal and features), in today's currency,
    and what was received in another one."""
    from app.models import PersonalFeaturePayment
    return _by_currency((p.amount, p.cur) for model in (SubscriptionPayment, PersonalSubscriptionPayment, FeaturePayment,
                                                         PersonalFeaturePayment)
                        for p in model.query.filter(model.paid_on >= since))


def _render(form=None, open_modal=None, credentials=None, status=200, password_form=None, payment_form=None,
            delete_form=None, delete_target=None):
    ctx = _shared(form=form, password_form=password_form, payment_form=payment_form, open_modal=open_modal,
                  credentials=credentials, delete_form=delete_form, delete_target=delete_target)
    businesses = ctx["businesses"]
    admins = {}
    for u in User.query.filter_by(role=Role.ADMIN).order_by(User.id):
        admins.setdefault(u.business_id, u)                    # first administrator of each business
    today = date.today()
    st = ctx["statuses"]
    year_start = date(today.year, 1, 1)
    collected_month, collected_month_also = _collected(today.replace(day=1))
    collected_year, collected_year_also = _collected(year_start)
    from app.utils import features

    return render_template(
        "platform/index.html", page="businesses", admins=admins, glimpse=glimpse([b.id for b in businesses], today),
        feats={b.id: features.states(b, today) for b in businesses}, plans=PLANS, methods=METHODS,
        branch_counts=_branch_counts(), free_branches=_free_branches(),
        today_iso=today.isoformat(), today_month=f"{today:%b}", grace_day=min(current_app.config.get("SUBSCRIPTION_GRACE_DAY", 5), 28),
        stats={"total": len(businesses), "active": sum(1 for b in businesses if b.is_active),
             "paid_next": sum(1 for b in businesses if b.is_active and st[b.id]["covers_next"]),
             "unpaid": sum(1 for b in businesses if st[b.id]["state"] in ("unpaid", "due")),
             "collected_month": collected_month, "collected_year": collected_year,
             "collected_month_also": collected_month_also, "collected_year_also": collected_year_also,
             "next_label": month_label(add_months(month_key(today), 1))},
        **ctx,
    ), status


@bp.route("/")
@platform_required
def index():
    return _render()


@bp.route("/businesses", methods=["POST"])
@platform_required
def create_business():
    form = NewBusinessForm()
    problem = missing_price("business")
    if problem:                                     # every business pays: not before the price is set
        flash(problem, "error")
        return redirect(url_for("platform.settings"))
    if not form.validate_on_submit():
        return _render(form, open_modal="businessModal", status=422)
    try:
        business = Business.create(form.name.data, username=form.username.data, currency=form.currency.data)
        first, _, last = form.admin_name.data.partition(" ")
        password = generate_temp_password()
        user = User.create(business, suggest_username(business.id, first, last), form.admin_name.data, password,
                           role=Role.ADMIN, email=form.admin_email.data, must_change_password=True)
        db.session.add(Employee(business_id=business.id, user_id=user.id, first_name=first, last_name=last,
                                email=form.admin_email.data, job_title="Administrator", salary=0))
        welcome_alert(user, password, by_platform=True)     # "your business is ready" + sign-in details by email
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        form.name.errors.append(str(e))
        return _render(form, open_modal="businessModal", status=422)
    return _render(credentials={"title": f"{business.name} is ready", "business": business, "user": user, "password": password,
                                "mail": (mail_results() or [None])[-1]})


@bp.route("/businesses/<ref>/active", methods=["POST"])
@platform_required
def toggle_business(ref):
    business = business_or_404(ref)
    if not business.is_active and not status(business)["covers_this"]:
        flash(f"{business.name} hasn't paid for {month_label(month_key(date.today()))}. Record a payment — "
              "that switches it back on.", "error")
        return redirect(url_for("platform.index"))
    business.is_active = not business.is_active
    business.off_reason = None if business.is_active else "manual"
    business_status_alert(business)                         # tell its administrators (email + notification)
    db.session.commit()
    flash(f"{business.name} is {'active again' if business.is_active else 'switched off: nobody can sign in'}", "success")
    for r in mail_results():
        if r["sent"] is False:
            flash(f"Couldn't email {r['to']}: {r['reason']}", "error")
    return redirect(url_for("platform.index"))


@bp.route("/businesses/<ref>/features/<key>", methods=["POST"])
@platform_required
def business_feature(ref, key):
    """Turn a paid feature on: its free first month (free=1), or a payment for 1, 3, 6 or 12 months."""
    from app.utils import features
    from app.utils.money import AmountError, parse

    business = business_or_404(ref)
    if key not in features.FEATURES:
        abort(404)
    name = features.FEATURES[key]["name"]
    try:
        seats = None
        if key == "desktop":                       # how many computers: one code each (app/utils/desktop_seats.py)
            from app.utils import desktop_seats
            raw = (request.form.get("seats") or "").strip()
            if not raw and not business.desktop_seats:
                raise features.FeatureError("Say on how many computers they may use the desktop app.")
            if raw:
                try:
                    seats = int(raw)
                except ValueError:
                    raise features.FeatureError("The number of computers is a whole number.")
                if seats < 1:
                    raise features.FeatureError("At least 1 computer.")
        if request.form.get("free"):
            p = features.record(g.platform_admin, business, key, months=1, free=True)
        else:
            try:
                cur = check_currency(request.form.get("currency"))     # before reading the amount in it
            except SubscriptionError as e:
                raise features.FeatureError(str(e)) from None
            try:
                amount = parse(request.form.get("amount"), cur)
            except AmountError as e:
                raise features.FeatureError(str(e))
            try:
                months = int(request.form.get("months") or 1)
            except ValueError:
                months = 0
            paid_on = None
            try:
                paid_on = date.fromisoformat(request.form.get("paid_on") or "")
            except ValueError:
                pass
            method = request.form.get("method") if request.form.get("method") in METHODS else "Other"
            p = features.record(g.platform_admin, business, key, months=months, amount=amount, paid_on=paid_on,
                                currency_sent=cur,
                                method=method, note=request.form.get("note"))
        if seats is not None:
            desktop_seats.set_count(business, seats)
        _feature_alert(business, p, name)
        db.session.commit()
    except desktop_seats_error() as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("platform.index"))
    except features.FeatureError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("platform.index"))
    flash(f"{business.name}: {name} {'free month' if p.free else 'paid'} — works until {features.long_day(p.ends_on)}.",
          "success")
    return redirect(url_for("platform.index"))


@bp.route("/personal/<int:user_id>/features/<key>", methods=["POST"])
@platform_required
def personal_feature(user_id, key):
    """A personal account's paid feature (AI suggests): its free first month (free=1), or 1, 3, 6 or 12 months paid."""
    from app.routes.personal.notifications.services import add
    from app.utils import features
    from app.utils.money import AmountError, parse

    person = db.get_or_404(PersonalUser, user_id)
    if key not in features.PERSONAL_FEATURES:
        abort(404)
    name = features.PERSONAL_FEATURES[key]["name"]
    try:
        if request.form.get("free"):
            p = features.record_personal(g.platform_admin, person, key, months=1, free=True)
        else:
            try:
                cur = check_currency(request.form.get("currency"))
            except SubscriptionError as e:
                raise features.FeatureError(str(e)) from None
            try:
                amount = parse(request.form.get("amount"), cur)
            except AmountError as e:
                raise features.FeatureError(str(e))
            try:
                months = int(request.form.get("months") or 1)
            except ValueError:
                months = 0
            try:
                paid_on = date.fromisoformat(request.form.get("paid_on") or "")
            except ValueError:
                paid_on = None
            method = request.form.get("method") if request.form.get("method") in METHODS else "Other"
            p = features.record_personal(g.platform_admin, person, key, months=months, amount=amount, paid_on=paid_on,
                                         currency_sent=cur, method=method, note=request.form.get("note"))
        until = features.long_day(p.ends_on)
        add(person, "subscription", f"{name} is on until {until}",
            ("Your free month of " if p.free else "Payment received for ") + name + ".", level="success",
            endpoint="personal.insights.index", key=f"feat-on:{p.id}", commit=False)
        db.session.commit()
    except features.FeatureError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("platform.personal"))
    flash(f"{person.name}: {name} {'free month' if p.free else 'paid'} — works until {features.long_day(p.ends_on)}.",
          "success")
    return redirect(url_for("platform.personal"))


@bp.route("/personal/features/<int:payment_id>/delete", methods=["POST"])
@platform_required
def delete_personal_feature_payment(payment_id):
    from app.models import PersonalFeaturePayment
    from app.utils import features

    p = db.get_or_404(PersonalFeaturePayment, payment_id)
    try:
        features.remove_personal(p)
        db.session.commit()
        flash("Payment removed.", "success")
    except features.FeatureError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("platform.subscriptions", business=f"p{p.personal_user_id}"))


def desktop_seats_error():
    from app.utils.desktop_seats import SeatError
    return SeatError


def _feature_alert(business, payment, name):
    """Tell the business's administrators (notification + email)."""
    from app.routes.platform.subscriptions import _tell_business
    from app.utils import features

    until = features.long_day(payment.ends_on)
    what = "Your free month of" if payment.free else "Payment received for"
    _tell_business(business, key=f"feat-on:{payment.id}", title=f"{name} is on until {until}",
                   body=f"{what} {name}.",
                   email={"subject": f"CountWellOne: {name} is on", "tone": "success",
                          "intro": f"{what} {name} for {business.name}. It works until {until}.",
                          "rows": [("Feature", name), ("From", features.long_day(payment.starts_on)), ("Until", until)]
                          + ([("Computers", str(business.desktop_seats or 0))] if payment.feature == "desktop" else [])
                          + ([] if payment.free else [("Amount", fmt(payment.amount, payment.cur, True))]),
                          "paragraphs": [features.FEATURES[payment.feature]["what"]]
                          + (["Give each computer's code to the person who will use it: Settings → Desktop app. They "
                              "then download it from their profile."] if payment.feature == "desktop" else [])})


@bp.route("/features/<int:payment_id>/delete", methods=["POST"])
@platform_required
def delete_feature_payment(payment_id):
    from app.models import FeaturePayment
    from app.utils import features

    p = db.get_or_404(FeaturePayment, payment_id)
    ref = p.business.username
    try:
        features.remove(p)
        db.session.commit()
        flash("Payment removed.", "success")
    except features.FeatureError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("platform.subscriptions", business=ref))


def _branch_counts():
    """{company id: branches it has, main included}."""
    from sqlalchemy import func
    rows = (Business.query.filter(Business.parent_id.isnot(None)).with_entities(Business.parent_id, func.count(Business.id))
            .group_by(Business.parent_id).all())
    return {pid: 1 + n for pid, n in rows}


def _free_branches():
    from app.utils.branches import FREE_BRANCHES
    return FREE_BRANCHES


@bp.route("/businesses/<ref>/branches", methods=["POST"])
@platform_required
def business_branches(ref):
    """How many branches a company may have, main included (after it has paid for more)."""
    from app.utils import branches

    business = business_or_404(ref)
    try:
        wanted = int((request.form.get("limit") or "").strip())
    except ValueError:
        wanted = 0
    have = branches.used(business)
    if wanted < max(1, have):
        flash(f"{business.name} has {have} branches now: the number can't be lower. They can delete a branch first.", "error")
        return redirect(url_for("platform.index"))
    business.branch_limit = None if wanted == branches.FREE_BRANCHES else wanted
    db.session.commit()
    flash(f"{business.name} may now have {wanted} branches (main included).", "success")
    return redirect(url_for("platform.index"))


@bp.route("/businesses/<ref>/on-site", methods=["POST"])
@platform_required
def business_on_site(ref):
    """Show the business's name and logo on the public site ("Trusted by …", site/_trusted.html) — only once the
    business has said yes."""
    business = business_or_404(ref)
    business.on_site = request.form.get("on") == "1"
    db.session.commit()
    flash(f"{business.name} is now shown on the website." if business.on_site
          else f"{business.name} is no longer shown on the website.", "success")
    return redirect(url_for("platform.index"))


@bp.route("/businesses/<ref>/rename", methods=["POST"])
@platform_required
def rename_business(ref):
    """A new name for the business: its pages, top bar, receipts, reports and emails use it at once (each branch
    carries the company's name too). The username, and so its sign-in address, stays."""
    business = business_or_404(ref)
    company = business.company
    name = " ".join((request.form.get("name") or "").split())[:120]
    if len(name) < 2:
        flash("Write the business's new name (at least 2 letters).", "error")
        return redirect(url_for("platform.index"))
    old = company.name
    if name != old:
        company.name = name
        for branch in Business.query.filter_by(parent_id=company.id):
            branch.name = name
        db.session.commit()
        flash(f"{old} is now called {name}. Its username stays {company.username}.", "success")
    return redirect(url_for("platform.index"))


@bp.route("/businesses/<ref>/delete", methods=["POST"])
@platform_required
def delete_business_route(ref):
    """Delete a business and all its data, for good. Needs its username typed again and the platform password."""
    business = business_or_404(ref)
    form = DeleteBusinessForm()
    valid = form.validate_on_submit()
    if valid and form.confirm_username.data != business.username:
        form.confirm_username.errors.append(f"That isn't {business.username}. Type it exactly to delete {business.name}.")
        valid = False
    if valid and not g.platform_admin.check_password(form.password.data):
        form.password.errors.append("That isn't your password.")
        valid = False
    if not valid:
        return _render(delete_form=form, delete_target=business, open_modal="deleteBusinessModal", status=422)
    name, username = business.name, business.username
    deleted = delete_business(business)
    db.session.commit()
    current_app.logger.warning("Business %s (%s) deleted by platform administrator %s: %s",
                               username, name, g.platform_admin.email, deleted)
    people, sales = deleted.get("users", 0), deleted.get("sales", 0)
    flash(f"{name} was deleted with all its data ({people} sign-in account{'s' if people != 1 else ''}, "
          f"{sales} sale{'s' if sales != 1 else ''}).", "success")
    for r in mail_results():
        if r["sent"] is False:
            flash(f"Couldn't email {r['to']}: {r['reason']}", "error")
    return redirect(url_for("platform.index"))


@bp.route("/businesses/<ref>/reset-admin", methods=["POST"])
@platform_required
def reset_admin(ref):
    """New temporary password for the business's first administrator (e.g. they forgot theirs)."""
    business = business_or_404(ref)
    user = User.query.filter_by(business_id=business.id, role=Role.ADMIN).order_by(User.id).first() or abort(404)
    password = generate_temp_password()
    user.set_password(password)
    user.must_change_password, user.is_active_account = True, True
    user.failed_logins, user.locked_until = 0, None
    new_password_alert(user, password, by="The CountWellOne platform administrator")
    db.session.commit()
    return _render(credentials={"title": f"New password for {user.full_name}", "business": business, "user": user, "password": password,
                                "mail": (mail_results() or [None])[-1]})


@bp.route("/password", methods=["POST"])
@platform_required
def change_password():
    form = PlatformPasswordForm()
    valid = form.validate_on_submit()
    if valid and not g.platform_admin.check_password(form.current_password.data):
        form.current_password.errors.append("That isn't your current password.")
        valid = False
    if valid:
        g.platform_admin.set_password(form.new_password.data)
        db.session.commit()
        flash("Password changed", "success")
        return redirect(url_for("platform.index"))
    return _render(password_form=form, open_modal="passwordModal", status=422)


# ---- Profile (name and picture, shown in the title bar) -----------------------------------------
@bp.route("/profile", methods=["POST"])
@platform_required
def profile():
    """The administrator's own name and picture. A picture is optional; "remove" takes it away (initials then)."""
    from app.utils.images import ImageError, photo_jpeg
    from app.utils.security import safe_next_url

    admin = g.platform_admin
    back = safe_next_url(request.form.get("next")) or url_for("platform.index")
    name = " ".join((request.form.get("full_name") or "").split())[:120]
    if len(name) < 2:
        flash("Write your name (at least 2 letters).", "error")
        return redirect(back)
    admin.full_name = name
    if request.form.get("remove") == "1":
        admin.photo, admin.photo_version = None, None
    elif request.files.get("photo") and request.files["photo"].filename:
        try:
            admin.photo = photo_jpeg(request.files.get("photo"))
        except ImageError as e:
            db.session.rollback()
            flash(str(e), "error")
            return redirect(back)
        admin.photo_version = (admin.photo_version or 0) + 1
    db.session.commit()
    flash("Your profile is saved.", "success")
    return redirect(back)


@bp.route("/profile/photo.jpg")
@platform_required
def profile_photo():
    data = g.platform_admin.photo if g.platform_admin.photo_version else None
    if not data:
        abort(404)
    from flask import Response

    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ---- Forgot password (platform administrator) --------------------------------------------------
RESET_PURPOSE = "platform-reset"


@bp.route("/forgot", methods=["GET", "POST"])
def forgot_password():
    form = ForgotPasswordForm()
    form.who.label.text = "Your email"
    if form.validate_on_submit():
        if PlatformAdmin.query.count() == 0:
            cfg = current_app.config
            PlatformAdmin.ensure(cfg.get("PLATFORM_ADMIN_EMAIL"), cfg.get("PLATFORM_ADMIN_PASSWORD"))
            db.session.commit()
        admin = PlatformAdmin.query.filter_by(email=form.who.data.lower()).first()
        if admin:
            minutes = current_app.config.get("PASSWORD_RESET_MINUTES", 60)
            link = url_for("platform.reset_password", token=make_reset_token(RESET_PURPOSE, admin), _external=True)
            send_email(admin.email, "CountWell Platform: reset your password", tone="security",
                       title="Reset your platform password",
                       intro="Someone asked to reset the password of the CountWellOne platform administrator account.",
                       paragraphs=[f"Click the button to choose a new password. The link works for {minutes} minutes, once."],
                       button=("Choose a new password", link),
                       note="If you didn't ask for this, ignore this email — your password stays the same.")
        return render_template("auth/forgot.html", form=form, sent=True, platform=True, step=None,
                               page_title="Forgot password")
    return render_template("auth/forgot.html", form=form, sent=False, platform=True, step=None, page_title="Forgot password")


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    admin = read_reset_token(RESET_PURPOSE, token, lambda i: db.session.get(PlatformAdmin, i) if isinstance(i, int) else None)
    form = ResetPasswordForm()
    if admin is not None and form.validate_on_submit():
        admin.set_password(form.new_password.data)
        admin.failed_logins, admin.locked_until = 0, None
        db.session.commit()
        send_email(admin.email, "CountWell Platform: your password was changed", tone="security",
                   title="Your platform password was changed",
                   intro="The password of the CountWellOne platform administrator account was reset with the link sent to this email.",
                   paragraphs=["If this wasn't you, reset it again straight away from the platform sign-in page."],
                   button=("Platform sign in", url_for("platform.login")),
                   note="Sent to the CountWellOne platform administrator.")
        session.pop(SESSION_KEY, None)
        flash("Your new password is saved. Sign in with it.", "success")
        return redirect(url_for("platform.login"))
    return render_template("auth/reset.html", form=form, account=admin, platform=True, step=None,
                           page_title="Choose a new password", name=None, again_url=url_for("platform.forgot_password"))


# ---- Subscriptions -------------------------------------------------------------------------------

@bp.route("/subscriptions")
@platform_required
def subscriptions():
    return _render_subscriptions()


def _render_subscriptions(payment_form=None, open_modal=None, status_code=200):
    today = date.today()
    month = request.args.get("month") or add_months(month_key(today), 1)
    try:
        month_label(month)
    except (ValueError, IndexError):
        month = add_months(month_key(today), 1)
    ctx = _shared(payment_form=payment_form, open_modal=open_modal)
    # One row per payer: every business, then every CountWell Personal account (pay_key = what the pop-up selects)
    rows = []
    for b in ctx["businesses"]:
        rows.append({"kind": "business", "name": b.name, "sub": b.username, "pay_key": b.username,
                     "status": ctx["statuses"][b.id], "covered": ctx["statuses"][b.id]["months"].get(month)})
    for u in ctx["personal_people"]:
        st = ctx["person_statuses"][u.id]
        rows.append({"kind": "personal", "name": u.name, "sub": u.email, "pay_key": f"p{u.id}",
                     "status": st, "covered": st["months"].get(month)})
    paid = [r for r in rows if r["covered"] is not None]

    # Payments, newest first; ?business=<username> or ?business=p<id> shows one payer
    payer = (request.args.get("business") or "").strip().lower() or None
    business_q = SubscriptionPayment.query
    personal_q = PersonalSubscriptionPayment.query
    payer_name = None
    if payer and payer[1:].isdigit() and payer[0] == "p":
        person = db.session.get(PersonalUser, int(payer[1:])) or abort(404)
        business_q, personal_q, payer_name = None, personal_q.filter_by(personal_user_id=person.id), person.name
    elif payer:
        chosen = business_or_404(payer)
        payer, payer_name = chosen.username, chosen.name
        business_q, personal_q = business_q.filter_by(business_id=chosen.id), None
    history = []
    for q, model in ((business_q, SubscriptionPayment), (personal_q, PersonalSubscriptionPayment)):
        if q is not None:
            history += q.order_by(model.paid_on.desc(), model.id.desc()).limit(200).all()
    history.sort(key=lambda p: (p.paid_on, p.id), reverse=True)

    month_payments = [r["covered"] for r in rows if r["covered"] not in (None, "free")]
    # a payment for several months counts its share for this month
    month_amount, month_also = _by_currency((money.divide_rounding_half_up(p.amount, p.months), p.cur) for p in month_payments)
    year_amount, year_also = _collected(date(today.year, 1, 1))
    from app.utils.features import FEATURES
    feature_q = FeaturePayment.query
    if payer and not (payer[1:].isdigit() and payer[0] == "p"):
        feature_q = feature_q.filter_by(business_id=chosen.id)
    elif payer:
        feature_q = None
    feature_history = (feature_q.order_by(FeaturePayment.paid_on.desc(), FeaturePayment.id.desc()).limit(200).all()
                       if feature_q is not None else [])
    from app.models import PersonalFeaturePayment
    from app.utils.features import PERSONAL_FEATURES
    person_q = PersonalFeaturePayment.query
    if payer and payer[1:].isdigit() and payer[0] == "p":
        person_q = person_q.filter_by(personal_user_id=int(payer[1:]))
    elif payer:
        person_q = None
    if person_q is not None:
        feature_history += person_q.order_by(PersonalFeaturePayment.paid_on.desc(),
                                             PersonalFeaturePayment.id.desc()).limit(200).all()
        feature_history.sort(key=lambda x: (x.paid_on or x.starts_on, x.id), reverse=True)
    latest = {}
    for fp in sorted(feature_history, key=lambda x: (x.ends_on, x.id)):
        owner = ("p", fp.personal_user_id) if isinstance(fp, PersonalFeaturePayment) else ("b", fp.business_id)
        latest[(owner, fp.feature)] = (owner[0], fp.id)
    return render_template(
        "platform/subscriptions.html", page="subscriptions", month=month, month_text=month_label(month),
        prev_month=add_months(month, -1), next_month=add_months(month, 1), rows=rows, history=history[:200],
        business_filter=payer, payer_name=payer_name, feature_history=feature_history[:200],
        feature_names={**FEATURES, **PERSONAL_FEATURES},
        latest_feature=set(latest.values()),
        summary={"paid": len(paid), "unpaid": len(rows) - len(paid),
                 "amount": month_amount, "amount_also": month_also,
                 "collected_year": year_amount, "collected_year_also": year_also},
        **ctx,
    ), status_code


@bp.route("/subscriptions/pay", methods=["POST"])
@platform_required
def pay_subscription():
    """A payment from a business (its username) or a CountWell Personal account ("p<id>")."""
    # first the currency, fresh from the database: the amount below is read in it
    sent = request.form.get("currency")              # the currency the form was shown in
    try:
        check_currency(sent)
        wrong_currency = None
    except SubscriptionError as e:                   # not set, or changed while the form was open: the amount can't be trusted
        wrong_currency = str(e)
    form = _payment_form(fresh=False)
    back = request.form.get("back") if request.form.get("back") in ("index", "subscriptions", "personal") else "subscriptions"
    valid = form.validate_on_submit()
    if wrong_currency:
        valid = False
        form.amount.errors = [wrong_currency]
    key = form.business.data or ""
    business = person = None
    if valid and key[:1] == "p" and key[1:].isdigit():
        person = db.session.get(PersonalUser, int(key[1:]))
    elif valid and key:
        business = Business.query.filter_by(username=key).first()
    if valid and business is None and person is None:
        form.business.errors = list(form.business.errors) + ["Select who paid"]
    if valid and (business is not None or person is not None):
        args = dict(start_month=form.start_month.data, months=form.months.data, amount=form.amount.data,
                    paid_on=form.paid_on.data, method=form.method.data, note=form.note.data, currency_sent=sent)
        try:
            if person is not None:
                payment, switched_on = record_personal_payment(g.platform_admin, person, **args)
            else:
                payment, switched_on = record_payment(g.platform_admin, business, **args)
        except SubscriptionError as e:
            db.session.rollback()
            form.start_month.errors = list(form.start_month.errors) + [str(e)]
        else:
            db.session.commit()
            flash(f"{payment.payer_name}: {fmt(payment.amount, payment.cur, True)} for {payment.period_label} recorded"
                  + (" — switched back on" if switched_on else ""), "success")
            if back == "index":
                return redirect(url_for("platform.index"))
            if back == "personal":
                return redirect(url_for("platform.personal"))
            return redirect(url_for("platform.subscriptions", month=payment.start_month))
    if back == "index":
        return _render(payment_form=form, open_modal="paymentModal", status=422)
    if back == "personal":
        return _render_personal(payment_form=form, open_modal="paymentModal", status_code=422)
    return _render_subscriptions(payment_form=form, open_modal="paymentModal", status_code=422)


@bp.route("/subscriptions/personal/<int:payment_id>/delete", methods=["POST"])
@platform_required
def delete_personal_subscription_payment(payment_id):
    payment = db.session.get(PersonalSubscriptionPayment, payment_id) or abort(404)
    text = f"{payment.payer_name}: {payment.period_label}"
    delete_personal_payment(payment)
    db.session.commit()
    flash(f"Payment removed ({text}).", "success")
    return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url)
                    else url_for("platform.subscriptions"))


@bp.route("/subscriptions/<int:payment_id>/delete", methods=["POST"])
@platform_required
def delete_subscription_payment(payment_id):
    payment = db.session.get(SubscriptionPayment, payment_id) or abort(404)
    text = f"{payment.business.name}: {payment.period_label}"
    delete_payment(payment)
    db.session.commit()
    flash(f"Payment removed ({text}).", "success")
    return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url)
                    else url_for("platform.subscriptions"))


# ---- Platform notifications ----------------------------------------------------------------------

@bp.route("/notifications")
@platform_required
def notifications():
    items = (PlatformNotification.query.filter_by(deleted_at=None).order_by(PlatformNotification.id.desc()).limit(200).all())
    return render_template("platform/notifications.html", page="notifications",
                           new_items=[n for n in items if n.read_at is None], old_items=[n for n in items if n.read_at],
                           **_shared())


@bp.route("/notifications/<int:note_id>")
@platform_required
def open_notification(note_id):
    note = PlatformNotification.query.filter_by(id=note_id, deleted_at=None).first_or_404()
    if note.read_at is None:
        note.read_at = utcnow()
        db.session.commit()
    return redirect(current_link(note.link, PLATFORM_PREFIX) or url_for("platform.notifications"))


@bp.route("/notifications/read-all", methods=["POST"])
@platform_required
def notifications_read_all():
    PlatformNotification.query.filter_by(read_at=None).update({PlatformNotification.read_at: utcnow()}, synchronize_session=False)
    db.session.commit()
    return redirect(url_for("platform.notifications"))


@bp.route("/notifications/<int:note_id>/delete", methods=["POST"])
@bp.route("/notifications/delete-read", methods=["POST"])
@platform_required
def notifications_delete(note_id=None):
    q = PlatformNotification.query.filter_by(deleted_at=None)
    q = q.filter_by(id=note_id) if note_id else q.filter(PlatformNotification.read_at.isnot(None))
    now = utcnow()
    q.update({PlatformNotification.deleted_at: now, PlatformNotification.read_at: db.func.coalesce(PlatformNotification.read_at, now)},
             synchronize_session=False)
    db.session.commit()
    return redirect(url_for("platform.notifications"))


# ---- CountWell Personal accounts ---------------------------------------------------------------------

def _render_personal(invite=None, error=None, form_data=None, status_code=200, payment_form=None, open_modal=None,
                     edit=None):
    """edit: {"id", "name", "email", "username", "currency", "error"} to open the Edit pop-up again after a mistake."""
    from app.routes.platform.personal.accounts import currencies, list_accounts

    people, problem = list_accounts(), None
    month_start = datetime.combine(date.today().replace(day=1), datetime.min.time())
    ctx = _shared(payment_form=payment_form)
    ctx["open_modal"] = open_modal or ("personalModal" if error else "editPersonModal" if edit else None)
    from app.utils import features
    today = date.today()
    person_feats = {p.id: [features.personal_state(p, key, today) for key in features.PERSONAL_FEATURES]
                    for p in ctx["personal_people"]}
    return render_template("platform/personal.html", page="personal", people=people, problem=problem, month_start=month_start,
                           currencies=currencies(), invite=invite, error=error, form_data=form_data or {}, edit=edit,
                           personal_fee=default_personal_fee(), person_feats=person_feats, plans=PLANS, methods=METHODS,
                           today_iso=today.isoformat(), **ctx), status_code


def _invite_email(person, link):
    """Email the set-password link. Returns the mail result (shown on the page)."""
    from config import PERSONAL_INVITE_DAYS
    send_email(person["email"], "CountWellOne: your personal account is ready", wait=True, tone="welcome",
               title="Your CountWell Personal account is ready",
               intro=f"Hi {person['name'].split()[0]}, a CountWell Personal account was created for you: all your bank "
                     "accounts, cash, properties, loans and savings goal in one private place.",
               rows=[("Sign in with", person["email"], True),
                     ("Subscription", (f"{price(default_personal_fee(), fee_currency(), True)} a month — this month is free"
                                       if fee_currency() and default_personal_fee() else "This month is free"))],
               paragraphs=[f"Click the button to choose your password. The link works for {PERSONAL_INVITE_DAYS} days, once."],
               button=("Choose my password", link),
               note="Your personal account is private: nobody else, not even the platform, sees your money.")
    return (mail_results() or [None])[-1]


@bp.route("/personal")
@platform_required
def personal():
    return _render_personal()


@bp.route("/personal", methods=["POST"])
@platform_required
def create_personal():
    from app.routes.platform.personal.accounts import PersonalError, create_account

    data = {k: request.form.get(k, "") for k in ("name", "email", "currency", "username")}
    try:
        user, link = create_account(data["name"], data["email"], data["currency"], data["username"])
    except PersonalError as e:
        db.session.rollback()
        return _render_personal(error=str(e), form_data=data, status_code=422)
    person = {"name": user.name, "email": user.email, "username": user.username}
    return _render_personal(invite={"title": f"{person['name']}'s personal account is ready", **person, "link": link,
                                    "mail": _invite_email(person, link)})


@bp.route("/personal/<email>/link", methods=["POST"])
@platform_required
def personal_link(email):
    from app.models import PersonalUser
    from app.routes.platform.personal.accounts import set_password_link

    user = PersonalUser.query.filter_by(email=email.strip().lower()).first() or abort(404)
    person, link = {"name": user.name, "email": user.email}, set_password_link(user)
    return _render_personal(invite={"title": f"New link for {person['name']}", **person, "link": link,
                                    "mail": _invite_email(person, link)})


@bp.route("/personal/<int:user_id>/edit", methods=["POST"])
@platform_required
def edit_personal(user_id):
    """Correct a person's name, email, username or main currency (the Edit pop-up)."""
    from app.routes.platform.personal.accounts import PersonalError, update_account

    user = db.session.get(PersonalUser, user_id) or abort(404)
    data = {k: request.form.get(k, "") for k in ("name", "email", "username", "currency")}
    try:
        changed = update_account(user, **data)
    except PersonalError as e:
        db.session.rollback()
        return _render_personal(edit={"id": user.id, **data, "error": str(e)}, status_code=422)
    flash(f"{user.name}: " + (", ".join(changed) + " saved." if changed else "nothing changed."), "success")
    if "username" in changed:
        flash(f"{user.name.split()[0]}'s pages are now at /{user.username}/ (old links to their pages no longer open).", "info")
    return redirect(url_for("platform.personal"))


@bp.route("/personal/<int:user_id>/delete", methods=["POST"])
@platform_required
def delete_personal(user_id):
    """Delete a CountWell Personal account and all its data. Its subscription payments stay (Subscriptions page)."""
    from app.routes.platform.personal.accounts import delete_account

    user = db.session.get(PersonalUser, user_id) or abort(404)
    if (request.form.get("confirm") or "").strip().lower() != (user.username or user.email).lower():
        flash(f"Not deleted: type {user.username or user.email} to confirm.", "error")
        return redirect(url_for("platform.personal"))
    name, kept = user.name, PersonalSubscriptionPayment.query.filter_by(personal_user_id=user.id).count()
    delete_account(user)
    flash(f"{name}'s account and all their data are deleted."
          + (f" Their {kept} subscription payment{'s' if kept != 1 else ''} stay on the Subscriptions page." if kept else ""),
          "success")
    return redirect(url_for("platform.personal"))


@bp.route("/personal/<int:user_id>/active", methods=["POST"])
@platform_required
def toggle_personal(user_id):
    """Switch a CountWell Personal account off by hand (or back on). Unpaid accounts are switched on by a payment."""
    user = db.session.get(PersonalUser, user_id) or abort(404)
    if user.switched_off and not personal_status(user)["covers_this"]:
        flash(f"{user.name} hasn't paid for {month_label(month_key(date.today()))}. Record a payment — that switches "
              "the account back on.", "error")
        return redirect(url_for("platform.personal"))
    set_personal_switched_off(user, not user.switched_off)
    db.session.commit()
    flash(f"{user.name}'s account is " + ("switched off: they can't sign in" if user.switched_off else "active again"), "success")
    return redirect(url_for("platform.personal"))
