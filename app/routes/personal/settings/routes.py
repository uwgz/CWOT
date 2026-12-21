"""Settings page: profile photo and name, base currency, heir, flag sensitivity, password, email, billing and
deleting the account. Each card posts to its own address and comes back here with a message."""
from flask import Response, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, logout_user

from app.models.personal.user import COUNTRIES
from app.routes.personal.settings import bp
from app.routes.personal.settings import services
from app.routes.personal.settings.forms import (CurrencyForm, DeleteForm, EmailForm, FlagsForm, HeirForm, NameForm,
                                                PasswordForm)
from app.routes.personal.settings.services import SettingsError
from app.routes.personal.transactions import services as transactions
from app.routes.personal.transactions.services import TransactionError
from app.utils.forms import first_error
from app.utils.permissions import personal_login_required
from app.utils.timezones import choices, valid


def _back():
    return redirect(url_for("personal.settings.index"))


def _run(form, action, success=None):
    """Validate the form, run action(form) and flash its message (or success, or the problem); back to Settings."""
    try:
        if not form.validate_on_submit():
            raise SettingsError(first_error(form))
        flash(action(form) or success)
    except (SettingsError, TransactionError) as e:
        flash(str(e))
    return _back()


@bp.route("")
@personal_login_required
def index():

    from app.utils import fx

    rates = fx.used_by(current_user)
    return render_template("personal/settings/index.html", flag_fields=transactions.flag_fields(current_user),
                           fx=rates, fx_report=fx.report_link(current_user, rates),
                           billing=services.billing_info(current_user), countries=COUNTRIES,
                           heir=services.heir_info(current_user), zones=choices())


@bp.route("/timezone", methods=["POST"])
@personal_login_required
def timezone():
    """Your time zone: empty = follow this browser's (the default); or one you choose."""
    from app.extensions import db

    name = (request.form.get("timezone") or "").strip()
    if name and not valid(name):
        flash("Choose a time zone from the list.")
        return _back()
    current_user.timezone_chosen = name or None
    db.session.commit()
    flash(f"Time zone: {name.replace('_', ' ')}." if name else "Time zone: this browser's.")
    return _back()


@bp.route("/currency", methods=["POST"])
@personal_login_required
def currency():
    return _run(CurrencyForm(), lambda f: services.set_base_currency(current_user, f.base.data))


@bp.route("/flags", methods=["POST"])
@personal_login_required
def flags():
    def save(f):
        if f.reset.data:
            transactions.reset_flag_prefs(current_user)
            return "Flag settings reset to the defaults."
        transactions.set_flag_prefs(current_user, f.values())
        return "Flag settings saved."
    return _run(FlagsForm(), save)


@bp.route("/photo")
@personal_login_required
def photo():
    """The signed-in person's profile picture. The ?v= in the address only changes when the photo does."""
    p = current_user.photo
    data = p.data if p is not None else None
    if not data:                                     # no photo, or one not in Vercel Blob
        abort(404)
    return Response(data, mimetype=p.mime)


@bp.route("/photo/upload", methods=["POST"])
@personal_login_required
def upload_photo():
    try:
        services.set_photo(current_user, request.files.get("photo"))
        flash("Profile photo updated.")
    except SettingsError as e:
        flash(str(e))
    return _back()


@bp.route("/photo/remove", methods=["POST"])
@personal_login_required
def remove_photo():
    services.remove_photo(current_user)
    flash("Profile photo removed.")
    return _back()


@bp.route("/name", methods=["POST"])
@personal_login_required
def name():
    return _run(NameForm(), lambda f: services.change_name(current_user, f.name.data), "Name updated.")


@bp.route("/heir", methods=["POST"])
@personal_login_required
def heir():
    return _run(HeirForm(), lambda f: services.set_heir(current_user, email=f.heir_email.data, dial=f.heir_dial.data,
                                                        phone=f.heir_phone.data), "Heir contact saved.")


@bp.route("/password", methods=["POST"])
@personal_login_required
def password():
    return _run(PasswordForm(), lambda f: services.change_password(current_user, current=f.current.data, new=f.new.data),
                "Password changed.")


@bp.route("/email", methods=["POST"])
@personal_login_required
def email():
    return _run(EmailForm(), lambda f: services.change_email(current_user, email=f.email.data, password=f.password.data),
                "Email updated. Use it the next time you sign in.")


@bp.route("/delete", methods=["POST"])
@personal_login_required
def delete_account():
    form = DeleteForm()
    try:
        if not form.validate_on_submit():
            raise SettingsError(first_error(form))
        services.delete_user(current_user._get_current_object(), password=form.password.data,
                             confirm=form.confirm.data)
    except SettingsError as e:
        flash(str(e))
        return _back()
    logout_user()
    session.clear()
    flash("Your account and all its data have been deleted.")  # after clear(), so it shows on the home page
    return redirect(url_for("personal.auth.login"))
