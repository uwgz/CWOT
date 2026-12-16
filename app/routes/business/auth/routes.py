"""Two-step sign-in (business, then username + password), sign out, password change, and "Forgot password?"."""
from datetime import timedelta

from flask import abort, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.routes.business.auth import bp
from app.routes.business.auth.forms import BusinessForm, ChangePasswordForm, CodeForm, ForgotPasswordForm, LoginForm, ResetPasswordForm
from app.extensions import db
from app.models import Business, User
from app.models.mixins import as_utc, utcnow
from app.routes.business.notifications.services import password_changed_alert, reset_link_alert
from app.utils import login_code
from app.utils.audit import audit
from app.utils.i18n import translate
from app.utils.security import safe_next_url, slow_no_account
from app.utils.tokens import make_reset_token, read_reset_token

PENDING_KEY = "login_business_id"
NEWS_SEEN = "login_news_seen"        # the business whose news was already shown during this sign-in


def _pending_business():
    business_id = session.get(PENDING_KEY)
    business = db.session.get(Business, business_id) if business_id else None
    return business if business and business.is_active else None


# ---------------------------------------------------------------- /b
@bp.route("/")
def start():
    """/firm: your business pages when signed in, otherwise the business sign-in."""
    return redirect(url_for("home") if current_user.is_authenticated else url_for("auth.login"))


# ---------------------------------------------------------------- step 1
@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    if request.args.get("change"):
        session.pop(PENDING_KEY, None)

    form = BusinessForm()
    if form.validate_on_submit():
        business = Business.find(form.business.data)
        if business:
            session[PENDING_KEY] = business.id
            from app.models import Announcement
            if Announcement.current():            # news from CountWell One first (only people of a business see it)
                session[NEWS_SEEN] = business.id  # (shown now: not again after the password)
                return redirect(url_for("workspace_news", biz=business.username,
                                        **({"next": request.args["next"]} if request.args.get("next") else {})))
            return redirect(login_address(business, next=request.args.get("next")))
        off = Business.query.filter_by(username=form.business.data.strip().lower(), is_active=False).first()
        if off and off.off_reason == "unpaid":
            message = ("This business is switched off because its CountWell One subscription isn't paid. "
                       "Your data is safe — pay the platform administrator to switch it back on.")
        elif off:
            message = "This business is switched off. Contact the platform administrator."
        else:
            message = "We couldn't find a business with that username. Check the spelling."
        form.business.errors.append(message)
    return render_template("business/auth/login.html", form=form, step=1, page_title="Sign in")


# ---------------------------------------------------------------- step 2: /<business username>/login/
def login_address(business, **args):
    """The username-and-password step of one business: /onetransport/login/ (?next=… to go on to a page)."""
    return url_for("workspace_login", biz=business.username, **{k: v for k, v in args.items() if v})


def workspace_login():
    """/onetransport/login/: the business comes from the address (a shared link, or step 1 just found it)."""
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    business = Business.find(g.get("url_biz"))
    if business is None:                     # unknown or switched off: step 1 says why
        return redirect(url_for("auth.login"))
    session[PENDING_KEY] = business.id
    return _credentials(business)


def news():
    """/onetransport/login/news/: announcements, once per sign-in — after the business username, or (when sign-in
    started from the business's address) after the password and before the code. It signs nobody in and is reached
    only from step 1 or a password just accepted."""
    from app.models import Announcement
    from app.utils.i18n import current as current_lang

    if current_user.is_authenticated:
        return redirect(url_for("home"))
    business = Business.find(g.get("url_biz"))
    if business is None:
        return redirect(url_for("auth.login"))
    after_password = request.args.get("then") == "code"
    if after_password:
        user = _code_user()                   # a password was just accepted here, the code is waiting
        allowed = user is not None and user.business.company.id == business.id
        later = url_for("workspace_code", biz=business.username)
    else:
        allowed = session.get(PENDING_KEY) == business.id
        later = login_address(business, next=safe_next_url(request.args.get("next")))
    items = Announcement.current() if allowed else []
    if not items:
        return redirect(later)
    session[NEWS_SEEN] = business.id
    lang = current_lang()
    return render_template("business/auth/news.html", business=business, items=[(a, *a.text(lang)) for a in items],
                           continue_url=later, after_password=after_password, step=None,
                           page_title="News from CountWell One")


def step_two(**args):
    """Where username and password are typed: /<business>/login/ once the business is known, else step 1 (/firm/login)."""
    business = _pending_business()
    return login_address(business, **args) if business else url_for("auth.login")


def _credentials(business):
    form = LoginForm()
    if form.validate_on_submit():
        cfg = current_app.config
        now = utcnow()
        username = User.normalize_username(form.username.data)
        from app.utils.branch_access import find_account
        user = find_account(business, username)        # in any branch of the business (one username per person)

        if user and user.is_locked(now):
            minutes = max(1, int((as_utc(user.locked_until) - now).total_seconds() // 60) + 1)
            form.password.errors.append(f"Too many wrong attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")
        elif user and not user.is_active and user.check_password(form.password.data):
            # switched off: said only after the right password, so guessing reveals nothing
            form.password.errors.append(user.off_reason)
        elif user and user.is_active and user.check_password(form.password.data):
            # The right password is not enough: a 6-digit code goes to their email first
            user.failed_logins = 0
            user.locked_until = None
            db.session.commit()
            try:
                shown = login_code.send("business", user, safe_next_url(request.args.get("next")))
            except login_code.LoginCodeError as e:
                form.password.errors.append(str(e))
            else:
                if shown:
                    flash(shown, "info")
                from app.models import Announcement
                if session.get(NEWS_SEEN) != business.id and Announcement.current():
                    # came straight to this business's address (no step 1): the news now, then the code
                    return redirect(url_for("workspace_news", biz=business.username, then="code"))
                return redirect(url_for("workspace_code", biz=business.username))
        else:
            if user is None:
                slow_no_account(form.password.data)
            if user:
                user.failed_logins += 1
                if user.failed_logins >= cfg["MAX_FAILED_LOGINS"]:
                    user.locked_until = now + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
                    user.failed_logins = 0
                    audit("account_locked", user=user)
                db.session.commit()
            # Same message whether the username exists or not
            form.password.errors.append("Incorrect username or password.")

    from app.routes.business.media import business_share
    return render_template("business/auth/credentials.html", form=form, business=business, step=2, page_title="Sign in",
                           share=business_share(business))


# ---------------------------------------------------------------- step 3: the code from the email
def _code_user():
    row = login_code.pending("business")
    user = db.session.get(User, row.account_id) if row else None
    return user if user and user.is_active else None


def _wrong_business(user, endpoint):
    """The code is for another business than the one in the address: go to that business's own address."""
    if user.business.company.username != g.get("url_biz"):
        return redirect(url_for(endpoint, biz=user.business.company.username))
    return None


def code():
    """/onetransport/login/code/: the 6-digit code from the email."""
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    user = _code_user()
    if user is None:
        flash("Sign in again to get a new code.", "info")
        return redirect(step_two())
    elsewhere = _wrong_business(user, "workspace_code")
    if elsewhere:
        return elsewhere
    form, error = CodeForm(), None
    if form.validate_on_submit():
        try:
            _, next_url = login_code.check("business", form.code.data)
        except login_code.LoginCodeError as e:
            error = str(e)
            if login_code.pending("business") is None:
                flash(error, "error")
                return redirect(step_two())
        else:
            user.last_login_at = utcnow()
            audit("sign_in", user=user)
            db.session.commit()
            session.clear()  # fresh session on sign-in
            # a lasting cookie; the 60 minutes of inactivity still apply
            session.permanent = True
            login_user(user)
            from app.utils import one_device
            one_device.signed_in_web(user)       # signed out on every other device (website and desktop app)
            db.session.commit()
            if user.must_change_password:
                return redirect(url_for("auth.change_password"))
            return redirect(safe_next_url(next_url) or url_for("home"))
    return render_template("auth/code.html", form=form, error=error, email=login_code.masked(user.email),
                           shown_code=None, resend_url=url_for("workspace_code_resend", biz=user.business.company.username),
                           back_url=step_two(), step=None, page_title="Enter your code",
                           business=user.business.company)


def resend_code():
    user = _code_user()
    if user is None:
        return redirect(step_two())
    if user.business.company.username != g.get("url_biz"):
        abort(404)
    try:
        flash(login_code.resend("business", user), "info")
    except login_code.LoginCodeError as e:
        flash(str(e), "error")
    return redirect(url_for("workspace_code", biz=user.business.company.username))


# ---------------------------------------------------------------- sign out / switch
def _sign_out():
    business_id = current_user.business.company.id if current_user.is_authenticated else None   # (a branch: its company)
    if current_user.is_authenticated:
        audit("sign_out")
        db.session.commit()
    # clear the session before logout_user(): its flag deletes the "Keep me signed in" cookie
    session.clear()
    logout_user()
    return business_id


@bp.route("/logout", methods=["POST"])
def logout():
    business_id = _sign_out()
    if business_id:
        session[PENDING_KEY] = business_id  # go straight back to the username step
    flash("You have been signed out.", "info")
    return redirect(step_two())


@bp.route("/switch-business", methods=["POST"])
def switch_business():
    _sign_out()
    return redirect(url_for("auth.login"))


def _from_popup():
    """Profile and Change password, opened as pop-ups from the account menu (business/auth/_account_modals.html),
    save with fetch and want a JSON answer instead of a page."""
    return request.headers.get("X-Requested-With") == "fetch"


# ---------------------------------------------------------------- password
@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    forced = current_user.must_change_password
    popup = _from_popup()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append("That isn't your current password.")
        else:
            current_user.set_password(form.new_password.data)
            if not forced:       # first sign-in (temporary password): nothing to warn about
                password_changed_alert(current_user)
            current_user.must_change_password = False
            current_user.account.must_change_password = False      # (signing in is with the account)
            audit("password_changed")
            db.session.commit()
            if popup:
                return jsonify(ok=True, message=translate("Your new password is saved."))
            flash("Your new password is saved.", "success")
            return redirect(url_for("home"))
    if popup and request.method == "POST":
        errors = {name: translate(errs[-1]) for name, errs in form.errors.items() if errs and name != "csrf_token"}
        if "csrf_token" in form.errors and not errors:
            errors["_"] = translate("The page was open too long. Reload it and try again.")
        return jsonify(ok=False, errors=errors), 422
    return render_template("business/auth/change_password.html", form=form, forced=forced, step=None, page_title="Change password")


# ---------------------------------------------------------------- forgot password
RESET_PURPOSE = "user-reset"
RESET_EVERY_SECONDS = 120     # at most one reset email per person every 2 minutes


def _recent_reset_request(user):
    from datetime import timedelta as _td

    from app.models import Notification

    last = (Notification.query.filter(Notification.user_id == user.id, Notification.key.like(f"reset-request:{user.id}:%"))
            .order_by(Notification.id.desc()).first())
    return last is not None and as_utc(last.created_at) > utcnow() - _td(seconds=RESET_EVERY_SECONDS)


def forgot_password():
    """/onetransport/login/forgot/ (step 2 → "Forgot password?"): email a link to choose a new password."""
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    business = Business.find(g.get("url_biz"))
    if business is None:                     # unknown or switched off: step 1 says why
        return redirect(url_for("auth.login"))
    session[PENDING_KEY] = business.id
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        who = form.who.data.lower()
        from app.utils.branch_access import family_ids
        user = (User.query.filter(User.business_id.in_(family_ids(business)), User.person_id.is_(None))
                .filter((db.func.lower(User.username) == who) | (db.func.lower(User.email) == who)).first())
        if user and user.is_active and user.email and not _recent_reset_request(user):
            link = url_for("workspace_reset", biz=business.username, token=make_reset_token(RESET_PURPOSE, user),
                           _external=True)
            reset_link_alert(user, link, current_app.config.get("PASSWORD_RESET_MINUTES", 60))
            audit("password_reset_requested", user=user)
            db.session.commit()
        # Same answer whether the account exists or not, so nobody can find out who has an account
        return render_template("auth/forgot.html", form=form, business=business, sent=True, step=None,
                               page_title="Forgot password")
    return render_template("auth/forgot.html", form=form, business=business, sent=False, step=None,
                           page_title="Forgot password")


def reset_password(token):
    """/onetransport/login/reset/<token>, the link from the email: choose a new password (works once, for a limited time)."""
    user = read_reset_token(RESET_PURPOSE, token, lambda i: db.session.get(User, i) if isinstance(i, int) else None)
    if user is not None and (not user.is_active or user.business.company.username != g.get("url_biz")):
        user = None
    form = ResetPasswordForm()
    if user is not None and form.validate_on_submit():
        user.set_password(form.new_password.data)
        user.must_change_password = False
        user.failed_logins, user.locked_until = 0, None
        password_changed_alert(user, "Your password was reset with the link sent to your email")
        audit("password_reset_by_email", user=user)
        db.session.commit()
        if current_user.is_authenticated:
            _sign_out()
        session[PENDING_KEY] = user.business_id
        flash("Your new password is saved. Sign in with it.", "success")
        return redirect(step_two())
    return render_template("auth/reset.html", form=form, account=user, step=None, page_title="Choose a new password",
                           name=user.first_name if user else None, again_url=url_for("workspace_forgot", biz=g.get("url_biz")) if g.get("url_biz") else url_for("auth.login"))


@bp.before_app_request
def enforce_password_change():
    """Users with a temporary password can't open anything until they choose their own."""
    if request.blueprint == "api":
        return None                       # the desktop app asks for the new password itself (app/routes/api/me.py)
    if current_user.is_authenticated and current_user.must_change_password:
        if request.endpoint not in {"auth.change_password", "auth.logout", "auth.switch_business", "workspace_reset", "static"}:
            return redirect(url_for("auth.change_password"))


# ---------------------------------------------------------------- profile picture
@bp.route("/account/photo", methods=["GET", "POST"])
@login_required
def photo():
    """Everyone sets their own profile picture (shown in the title bar, menus and lists of their business)."""
    from app.utils.images import ImageError, photo_jpeg

    if getattr(current_user, "kind", "") != "business":
        return redirect(url_for("home"))
    error = None
    popup = _from_popup()
    if request.method == "GET" and popup:                  # the Profile pop-up: the time zones to choose from
        from app.utils.timezones import choices
        return jsonify(zones=choices(), own=current_user.timezone or "")
    if request.method == "POST":
        try:
            current_user.photo = photo_jpeg(request.files.get("photo"))
        except ImageError as e:
            error = str(e)
        else:
            current_user.photo_version = (current_user.photo_version or 0) + 1
            from app.utils.branch_access import sync_person
            sync_person(current_user, photo=True)                  # the same picture in every branch
            audit("photo_changed")
            db.session.commit()
            flash("Your profile picture is saved.", "success")
            if popup:
                return jsonify(ok=True)                    # the page reloads, with the message
            return redirect(url_for("auth.photo"))
        if popup:
            return jsonify(ok=False, error=translate(error)), 422
    return _profile(error=error)


def _profile(error=None, tz_error=None):
    from app.utils.timezones import choices, name_for

    return render_template("business/auth/photo.html", error=error, tz_error=tz_error, step=None, page_title="Profile",
                           zones=choices(), zone_now=name_for(current_user),
                           zone_own=bool(current_user.timezone)), (422 if error or tz_error else 200)


@bp.route("/account/timezone", methods=["POST"])
@login_required
def set_timezone():
    """Your own time zone: your day, and the 10 PM work-report reminder, are counted in it."""
    from app.utils.timezones import valid

    if getattr(current_user, "kind", "") != "business":
        return redirect(url_for("home"))
    name = (request.form.get("timezone") or "").strip()
    if name and not valid(name):
        if _from_popup():
            return jsonify(ok=False, error=translate("Choose a time zone from the list.")), 422
        return _profile(tz_error="Choose a time zone from the list.")
    current_user.timezone = name or None
    from app.utils.branch_access import sync_person
    sync_person(current_user)
    audit("timezone_changed", name or "business time zone")
    db.session.commit()
    if _from_popup():
        return jsonify(ok=True, message=translate("Your time zone is saved."))
    flash("Your time zone is saved.", "success")
    return redirect(url_for("auth.photo"))


@bp.route("/account/photo/delete", methods=["POST"])
@login_required
def delete_photo():
    if getattr(current_user, "kind", "") == "business" and current_user.photo_version:
        current_user.photo = None
        current_user.photo_version = None
        from app.utils.branch_access import sync_person
        sync_person(current_user, photo=True)
        audit("photo_removed")
        db.session.commit()
        flash("Your profile picture is removed; your initials are shown instead.", "success")
    if _from_popup():
        return jsonify(ok=True)                            # the page reloads, with the message
    return redirect(url_for("auth.photo"))
