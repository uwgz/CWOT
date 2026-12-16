"""CountWell Personal sign-in, built like the business and platform sign-in: the same card pages (auth/…),
the same "Forgot password?" and reset pages. The one landing page for everybody is "/"."""
from flask import abort, flash, g, redirect, render_template, request, session, url_for
from flask_login import logout_user

from app.routes.personal.auth import bp
from app.extensions import db
from app.models import PersonalUser
from app.routes.business.auth.forms import CodeForm
from app.routes.personal.auth.forms import ForgotPasswordForm, LoginForm, ResetPasswordForm
from app.routes.personal.auth.services import (AuthError, authenticate, request_reset, set_new_password, start_session,
                                               user_from_token)
from app.utils import login_code
from app.utils.permissions import is_personal_user
from app.utils.security import cron_allowed, safe_next_url
from config import PERSONAL_INVITE_DAYS


def _signed_in():
    return redirect(url_for("personal.dashboard.index"))


@bp.route("/")
def home():
    """/private: your dashboard when signed in, otherwise the sign-in page."""
    return _signed_in() if is_personal_user() else redirect(url_for("personal.auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if is_personal_user():           # a business sign-in doesn't count here
        return _signed_in()
    form = LoginForm()
    if not form.next.data:
        form.next.data = request.args.get("next", "")
    error, status = None, 200
    if form.validate_on_submit():
        try:
            user = authenticate(form.email.data, form.password.data, request.remote_addr)
            # The right password is not enough: a 6-digit code goes to their email first
            shown = login_code.send("personal", user, safe_next_url(form.next.data))
        except (AuthError, login_code.LoginCodeError) as e:
            error, status = str(e), 422
        else:
            if shown:
                flash(shown, "info")
            from app.models import Announcement
            if Announcement.current():                 # news from CountWell One first, then the code
                return redirect(_news_address(user))
            return redirect(_code_address(user))
    elif request.method == "POST":
        status = 422
    return render_template("personal/auth/login.html", form=form, error=error, personal=True,
                           step=None, page_title="CountWell Personal sign in"), status


def _code_user():
    row = login_code.pending("personal")
    return db.session.get(PersonalUser, row.account_id) if row else None


def _code_address(user):
    """After the password, the code step is at the person's own address: /jean.habimana/login/code/."""
    return url_for("personal_code", person=user.username)


def _news_address(user):
    return url_for("personal_news", person=user.username)


def news():
    """/jean.habimana/login/news/: announcements after the right password, before the code. Signs nobody in;
    reached only right after a password was accepted."""
    from app.models import Announcement
    from app.utils.i18n import current as current_lang

    if is_personal_user():
        return _signed_in()
    user = _code_user()
    if user is None:
        return redirect(url_for("personal.auth.login"))
    if user.username != g.get("url_person"):
        return redirect(_news_address(user))
    items = Announcement.current()
    if not items:
        return redirect(_code_address(user))
    lang = current_lang()
    return render_template("business/auth/news.html", business=None, greet=user.name.split()[0] if user.name else "",
                           items=[(a, *a.text(lang)) for a in items], continue_url=_code_address(user),
                           after_password=True, personal=True, step=None, page_title="News from CountWell One")


def code():
    """/jean.habimana/login/code/: the 6-digit code from the email."""
    if is_personal_user():
        return _signed_in()
    user = _code_user()
    if user is None:
        flash("Sign in again to get a new code.", "info")
        return redirect(url_for("personal.auth.login"))
    if user.username != g.get("url_person"):
        return redirect(_code_address(user))
    form, error = CodeForm(), None
    if form.validate_on_submit():
        try:
            _, next_url = login_code.check("personal", form.code.data)
        except login_code.LoginCodeError as e:
            error = str(e)
            if login_code.pending("personal") is None:
                flash(error, "error")
                return redirect(url_for("personal.auth.login"))
        else:
            start_session(user)
            return redirect(safe_next_url(next_url) or url_for("personal.dashboard.index"))
    return render_template("auth/code.html", form=form, error=error, email=login_code.masked(user.email), personal=True,
                           shown_code=None, resend_url=url_for("personal_code_resend", person=user.username),
                           back_url=url_for("personal.auth.login"), step=None, page_title="Enter your code")


def resend_code():
    user = _code_user()
    if user is None:
        return redirect(url_for("personal.auth.login"))
    if user.username != g.get("url_person"):
        abort(404)
    try:
        flash(login_code.resend("personal", user), "info")
    except login_code.LoginCodeError as e:
        flash(str(e), "error")
    return redirect(_code_address(user))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if is_personal_user():
        return _signed_in()
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        request_reset(form.who.data)
        # Same answer whether the account exists or not, so nobody can find out who has an account
        return render_template("auth/forgot.html", form=form, sent=True, personal=True, step=None,
                               page_title="Forgot password")
    return render_template("auth/forgot.html", form=form, sent=False, personal=True, step=None,
                           page_title="Forgot password")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    """The link from an email (forgot password, a new account, or an heir): choose a password."""
    user = user_from_token(token)
    form = ResetPasswordForm()
    if user is not None and form.validate_on_submit():
        set_new_password(user, form.new_password.data)
        if is_personal_user():
            logout_user()
            session.clear()
        flash("Your new password is saved. Sign in with it.", "success")
        return redirect(url_for("personal.auth.login"))
    return render_template("auth/reset.html", form=form, account=user, personal=True, invite_days=PERSONAL_INVITE_DAYS,
                           step=None, page_title="Choose a password", name=user.name.split()[0] if user else None,
                           again_url=url_for("personal.auth.forgot_password"))


@bp.route("/logout", methods=["POST"])
def logout():
    """Sign out (a button, like the business one). Signing out after inactivity is app/utils/session_guard.py."""
    session.clear()
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("personal.auth.login"))


@bp.route("/cron/inactivity")
def cron_inactivity():
    """For a hosting scheduler: GET with "Authorization: Bearer <CRON_SECRET>" once a day.
    (Or run `flask personal-inactivity`.) Without CRON_SECRET this address doesn't exist."""
    from app.routes.personal.settings.services import run_inactivity_check

    if not cron_allowed(request):
        return "", 404
    warned, told = run_inactivity_check()
    return {"ok": True, "warned": warned, "heirs_told": told}
