"""Settings (/<business>/settings): the business's logo and contact details (managers and administrators)
and its currency (administrators only)."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.extensions import db
from app.models import Role
from app.routes.business.settings import bp
from app.routes.business.settings.forms import CurrencyForm, DetailsForm
from app.routes.business.settings.owners import owners_context
from app.routes.business.settings.services import SettingsError, confirm_currency
from app.routes.business.media import SHARE_DEFAULT, business_share
from app.utils.audit import audit
from app.utils.images import ImageError, logo_png
from app.utils.permissions import require_role
from app.utils.colors import DEFAULTS, SUGGESTED, SUGGESTED_EXTRA
from app.utils.timezones import DEFAULT, choices, valid

EDIT_ROLE = Role.MANAGER       # logo and contact details
CURRENCY_ROLE = Role.ADMIN


# a branch changes only its own contact details; everything else is the company's, set in the main branch
BRANCH_ENDPOINTS = {"settings.index", "settings.details"}


@bp.before_request
def company_settings_in_main_branch():
    if not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
        return None
    if current_user.business.is_branch and request.endpoint not in BRANCH_ENDPOINTS:
        flash("Logo, colours, currency, tax and branches are the business's, for every branch: change them in the "
              "main branch.", "info")
        return redirect(url_for("settings.index"))
    return None


def _render(form=None, details=None, logo_error=None, status=200):
    business = current_user.business
    if business.is_branch:
        return render_template("business/settings/branch.html", page_title="Settings", page_detail=business.branch_label,
                               business=business, company=business.company,
                               details=details or DetailsForm(obj=business)), status
    if form is None:
        form = CurrencyForm(currency=business.currency)
    if details is None:
        details = DetailsForm(obj=business)
    return render_template("business/settings/index.html", page_title="Settings", page_detail="logo, contact details and currency",
                           business=business, form=form, details=details, logo_error=logo_error,
                           locked=business.currency_locked, can_currency=current_user.has_role(CURRENCY_ROLE),
                           zones=choices(), zone=business.timezone or DEFAULT,
                           color_defaults=DEFAULTS, dark_suggested=SUGGESTED,
                           any_suggested=SUGGESTED_EXTRA, share_max=SHARE_MAX, share_info=business_share(business),
                           share_default=SHARE_DEFAULT.format(name=business.name),
                           offline_people=_offline_people(business),
                           features_list=_features(business), fee_cur=_fee_cur(),
                           desktop=_desktop(business),
                           **tax_context(business),
                           **branch_context(business),
                           **(owners_context(business) if current_user.has_role(Role.ADMIN) else {})), status


def _features(business):
    from app.utils import features
    return features.states(business)


def _desktop(business):
    """Settings → Desktop app (administrators): the computers' codes and who has them."""
    from app.utils import desktop_seats
    if not current_user.has_role(Role.ADMIN) or not (business.desktop_seats or business.desktop_on):
        return None
    return desktop_seats.summary(business)


def _fee_cur():
    from app.routes.platform.subscriptions import fee_currency
    return fee_currency()


def _offline_people(business):
    from app.utils import offline_lock

    if not (business.offline_mode and current_user.has_role(Role.ADMIN)):
        return []
    return offline_lock.people(business.id)


@bp.route("/")
@require_role(EDIT_ROLE)
def index():
    return _render()


SHARE_MAX = 160


@bp.route("/share", methods=["POST"])
@require_role(EDIT_ROLE)
def share():
    """The text shown under the business's name when its address is shared (WhatsApp, Telegram …)."""
    # line breaks, tabs and other invisible characters become spaces; then runs of spaces become one
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in (request.form.get("share_text") or "")).split())
    if len(text) > SHARE_MAX:
        flash("Keep it short: at most 160 letters.", "error")
        return redirect(url_for("settings.index") + "#share")
    current_user.business.share_text = text or None
    audit("business_share_text", text or "-")
    db.session.commit()
    flash("Saved. Apps that already showed your link may keep the old preview for a few days.", "success")
    return redirect(url_for("settings.index") + "#share")


@bp.route("/currency", methods=["POST"])
@require_role(CURRENCY_ROLE)
def currency():
    form = CurrencyForm()
    if not form.validate_on_submit():
        return _render(form, status=422)
    try:
        old, new = confirm_currency(current_user.business, form.currency.data)
    except SettingsError as e:
        flash(str(e), "error")
        return redirect(url_for("settings.index"))
    db.session.commit()
    flash(f"Your currency is {new}." if old == new else f"Your currency is now {new} (was {old}).", "success")
    return redirect(url_for("settings.index"))


COLOR_FIELDS = (("bar", "bar_color"), ("primary", "color_primary"), ("second", "color_second"), ("third", "color_third"))
TOO_LIGHT = {"bar": "The top bar colour is too light for the white writing on it. Choose a darker one.",
             "primary": "The main colour is too light for the white writing on buttons. Choose a darker one."}


@bp.route("/colors", methods=["POST"])
@require_role(CURRENCY_ROLE)
def colors():
    """The business's own colours (top bar + the three colours of its logo), for everyone in it (administrators only).
    An empty box keeps CountWell One's colour for that one."""
    from app.utils.colors import MIN_CONTRAST, clean_color, contrast_with_white

    business = current_user.business
    if request.form.get("reset"):
        chosen = {attr: None for _, attr in COLOR_FIELDS}
    else:
        chosen = {}
        for key, attr in COLOR_FIELDS:
            value = (request.form.get(key) or "").strip()
            if not value:
                chosen[attr] = None
                continue
            try:
                chosen[attr] = clean_color(value)
            except ValueError:
                flash("Choose each colour from the picker, or type its code like #14213D.", "error")
                return redirect(url_for("settings.index") + "#colors")
            if key in TOO_LIGHT and contrast_with_white(chosen[attr]) < MIN_CONTRAST:
                flash(TOO_LIGHT[key], "error")
                return redirect(url_for("settings.index") + "#colors")
    for attr, value in chosen.items():
        setattr(business, attr, value)
    audit("business_colors", " ".join(v or "-" for v in chosen.values()))
    db.session.commit()
    flash("Your colours are saved. Everyone in the business sees them now." if any(chosen.values())
          else "CountWell One's colours are back.", "success")
    return redirect(url_for("settings.index") + "#colors")


@bp.route("/timezone", methods=["POST"])
@require_role(CURRENCY_ROLE)
def timezone():
    """The business's time zone: for everyone who hasn't chosen their own (work-report days and reminders)."""
    name = (request.form.get("timezone") or "").strip()
    if not valid(name):
        flash("Choose a time zone from the list.", "error")
        return redirect(url_for("settings.index") + "#timezone")
    current_user.business.timezone = name
    audit("business_timezone", name)
    db.session.commit()
    flash(f"Time zone saved: {name.replace('_', ' ')}.", "success")
    return redirect(url_for("settings.index") + "#timezone")


@bp.route("/clock-in", methods=["POST"])
@require_role(CURRENCY_ROLE)
def clock_in_rule():
    """Everyone must clock in (Reports → Punch) before using the app, or only gets a reminder."""
    on = request.form.get("required") == "1"
    current_user.business.clock_in_required = on
    audit("business_clock_in_required", "on" if on else "off")
    db.session.commit()
    flash("Clock-in is now required: everyone must clock in before using the app." if on
          else "Clock-in is optional: people get a reminder once a day.", "success")
    return redirect(url_for("settings.index") + "#clockin")


@bp.route("/manufacturing", methods=["POST"])
@require_role(CURRENCY_ROLE)
def manufacturing():
    """Manufacturing on or off, for the company and all its branches. On: recipes, Make and the Production report
    appear (Stock, Reports). Off: they are hidden again; recipes and runs already recorded are kept."""
    on = request.form.get("on") == "1"
    company = current_user.business.company
    company.manufacturing = on
    audit("business_manufacturing", "on" if on else "off")
    db.session.commit()
    flash("Manufacturing is on: write your recipes on the Stock page, then press Make when you produce." if on
          else "Manufacturing is off. Recipes and production already recorded are kept, ready if you switch it on again.",
          "success")
    return redirect(url_for("settings.index") + "#manufacturing")


@bp.route("/details", methods=["POST"])
@require_role(EDIT_ROLE)
def details():
    form = DetailsForm()
    if not form.validate_on_submit():
        return _render(details=form, status=422)
    business = current_user.business
    for name in ("contact_phone", "contact_email", "contact_address", "tax_id"):
        setattr(business, name, getattr(form, name).data or None)
    audit("business_details", f"{business.contact_phone or ''} · {business.contact_email or ''}")
    db.session.commit()
    flash("Contact details saved. They are printed at the top of your reports.", "success")
    return redirect(url_for("settings.index"))


@bp.route("/logo", methods=["POST"])
@require_role(EDIT_ROLE)
def logo():
    business = current_user.business
    try:
        business.logo = logo_png(request.files.get("logo"))
    except ImageError as e:
        db.session.rollback()
        return _render(logo_error=str(e), status=422)
    business.logo_version = (business.logo_version or 0) + 1
    audit("business_logo", "uploaded")
    db.session.commit()
    flash("Your logo is saved. Everyone in the business now sees it instead of CountWell One's, and it is on your reports.",
          "success")
    return redirect(url_for("settings.index"))


@bp.route("/logo/delete", methods=["POST"])
@require_role(EDIT_ROLE)
def delete_logo():
    business = current_user.business
    if business.logo_version:
        business.logo = None
        business.logo_version = None
        audit("business_logo", "removed")
        db.session.commit()
        flash("Logo removed: CountWell One's logo is shown again.", "success")
    return redirect(url_for("settings.index"))


@bp.route("/offline/end", methods=["POST"])
@require_role(Role.ADMIN)
def offline_end():
    """Settings → Working offline: end someone's offline session (their computer was lost …). What they recorded
    offline is thrown away; everyone can change things again at once."""
    from app.utils import offline_lock

    s = offline_lock.active_session(current_user.business_id)
    if s is None:
        flash("Nobody is working offline now.", "info")
        return redirect(url_for("settings.index") + "#offline")
    try:
        offline_lock.discard(current_user, s)
    except offline_lock.OfflineError as e:
        flash(str(e), "error")
        return redirect(url_for("settings.index") + "#offline")
    db.session.commit()
    flash(f"{s.user_name}'s offline session is ended. What they recorded offline will not be sent. Everyone can change "
          "things again.", "success")
    return redirect(url_for("settings.index") + "#offline")


@bp.route("/desktop/give", methods=["POST"])
@require_role(Role.ADMIN)
def desktop_give():
    """Give one of the business's desktop app codes to one person — for good (app/utils/desktop_seats.py)."""
    from app.models import User
    from app.utils import desktop_seats

    business = current_user.business
    person = User.query.filter_by(business_id=business.id,
                                  username=User.normalize_username(request.form.get("person") or "")).first()
    try:
        dc = desktop_seats.give(current_user, business, request.form.get("code"), person)
        audit("desktop_code_given", f"…{dc.last4} → {person.full_name}")
        db.session.commit()
    except desktop_seats.SeatError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("settings.index") + "#desktop")
    from app.routes.business.notifications.services import notify
    notify(business.id, [person], kind="account", key=f"desktop-code:{dc.id}",
           title="You can use the CountWell One desktop app",
           body="Download it for Windows: your name at the top right → Download for Windows. Then sign in as usual.",
           link="/download")
    db.session.commit()
    flash(f"{person.full_name} has the desktop app now: Download for Windows is in their profile.", "success")
    return redirect(url_for("settings.index") + "#desktop")


@bp.route("/offline", methods=["POST"])
@require_role(Role.ADMIN)
def offline_switch():
    """Settings → Working offline: fully online, or allow working offline (then choose who). Only when the platform
    made the business "online and offline"."""
    from app.utils import offline_lock

    business = current_user.business
    if not business.offline_mode:
        flash("This business works online only. To work offline, contact the CountWell One team.", "error")
        return redirect(url_for("settings.index") + "#offline")
    want = request.form.get("enabled") == "1"
    if not want and offline_lock.active_session(business.id):
        flash("Someone is working offline now. End their session first, then make the business fully online.", "error")
        return redirect(url_for("settings.index") + "#offline")
    business.offline_enabled = want or None
    audit("offline_switch", "working offline allowed" if want else "fully online")
    db.session.commit()
    flash("Working offline is allowed. Choose below who may." if want else "The business is fully online: nobody can work offline.",
          "success")
    return redirect(url_for("settings.index") + "#offline")



# ---------------------------------------------------------------- receipts and tax (app/utils/taxes.py)
def tax_context(business):
    from app.models import TaxRate
    from app.utils import taxes
    from app.utils.tenant import for_business

    rates = for_business(TaxRate, business.id).order_by(TaxRate.position, TaxRate.id).all()
    return {"tax_rates": rates, "countries": taxes.country_choices(), "country_presets": taxes.presets(business.country_code)}


def _back_to_tax():
    return redirect(url_for("settings.index") + "#receipts")


@bp.route("/receipts", methods=["POST"])
@require_role(CURRENCY_ROLE)
def receipts():
    """The country, whether the business is registered for tax (VAT) and the line at the bottom of receipts."""
    from app.utils import taxes

    business = current_user.business.company        # the company's, for all its branches (sales read it from there)
    code = (request.form.get("country") or "").strip().upper()
    if code not in taxes.COUNTRIES:
        flash("Choose a country from the list.", "error")
        return _back_to_tax()
    footer = " ".join((request.form.get("receipt_footer") or "").split())
    if len(footer) > 200:
        flash("Keep the line at the bottom short: at most 200 letters.", "error")
        return _back_to_tax()
    business.country = code
    business.vat_registered = request.form.get("vat_registered") == "1"
    business.receipt_footer = footer or None
    added = taxes.start(business) if business.vat_registered else 0
    audit("business_receipts", f"{code} vat={'on' if business.vat_registered else 'off'}")
    db.session.commit()
    if business.vat_registered:
        flash("Saved. Receipts now show the tax inside each price. Your country's usual rates were added below: check them."
              if added else "Saved. Receipts now show the tax inside each price.", "success")
    else:
        flash("Saved. Receipts show no tax.", "success")
    return _back_to_tax()


@bp.route("/taxes", methods=["POST"])
@require_role(CURRENCY_ROLE)
def tax_rates():
    """Add, change, make default or remove a tax rate (one row of Settings → Receipts and tax)."""
    from app.models import Product, TaxRate
    from app.utils import taxes
    from app.utils.tenant import for_business

    business = current_user.business.company        # the company's rates, for all its branches
    action = request.form.get("action") or "save"
    rate_id = request.form.get("id")
    rate = None
    if rate_id:
        rate = for_business(TaxRate, business.id).filter_by(id=int(rate_id) if rate_id.isdigit() else -1).first()
        if rate is None:
            flash("That tax rate no longer exists.", "error")
            return _back_to_tax()
    if action == "delete" and rate is not None:
        from app.utils.branch_access import family_ids

        Product.query.filter(Product.business_id.in_(family_ids(business)), Product.tax_rate_id == rate.id).update(
            {Product.tax_rate_id: None}, synchronize_session=False)     # every branch's products that used it
        was_default, label = rate.is_default, rate.label
        db.session.delete(rate)
        db.session.flush()
        if was_default:
            first = for_business(TaxRate, business.id).order_by(TaxRate.position, TaxRate.id).first()
            if first is not None:
                first.is_default = True
        audit("tax_rate_deleted", label)
        db.session.commit()
        flash(f"{label} removed. Its products now use the default rate; past receipts don't change.", "success")
        return _back_to_tax()
    if action == "default" and rate is not None:
        for other in for_business(TaxRate, business.id).all():
            other.is_default = other.id == rate.id
        audit("tax_rate_default", rate.label)
        db.session.commit()
        flash(f"{rate.label} is now the default for products.", "success")
        return _back_to_tax()
    # add or change
    code = (request.form.get("code") or "").strip().upper()[:4]
    name = " ".join((request.form.get("name") or "").split())[:40]
    raw = (request.form.get("rate") or "").strip()
    if not name:
        flash("Give the tax a name, e.g. VAT.", "error")
        return _back_to_tax()
    try:
        bp_value = None if raw == "" or raw.lower() in ("exempt", "-") else taxes.parse_rate(raw)
    except ValueError as exc:
        flash(str(exc) + ".", "error")
        return _back_to_tax()
    if rate is None:
        count = for_business(TaxRate, business.id).count()
        rate = TaxRate(business_id=business.id, position=count, is_default=count == 0)
        db.session.add(rate)
    rate.code, rate.name, rate.rate_bp = code, name, bp_value
    audit("tax_rate_saved", f"{code} {name} {bp_value}")
    db.session.commit()
    flash(f"Saved: {rate.label}. New sales use it; past receipts don't change.", "success")
    return _back_to_tax()


# ---------------------------------------------------------------- branches (app/utils/branches.py)
def branch_context(business):
    from app.utils import branches

    if not current_user.has_role(Role.ADMIN) or business.is_branch:
        return {"branch_list": None}
    return {"branch_list": branches.every(business), "branch_limit": branches.limit(business),
            "branch_can_add": branches.can_add(business)}


def _back_to_branches():
    """Back to the page the pop-up was opened on (the account menu works on every page), else Settings → Branches."""
    there = request.form.get("next") or ""
    if there.startswith("/") and not there.startswith("//") and "\\" not in there:
        return redirect(there + ("#branches" if there.rstrip("/").endswith("/settings") else ""))
    return redirect(url_for("settings.index") + "#branches")


@bp.route("/branches", methods=["POST"])
@require_role(Role.ADMIN)
def branch_create():
    """A new, empty branch: its own stock, sales, money and employees."""
    from app.utils import branches

    company = current_user.business
    try:
        branch = branches.create(company, name=request.form.get("name"), slug=request.form.get("slug"),
                                 address=request.form.get("address"), phone=request.form.get("phone"))
    except branches.BranchError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back_to_branches()
    audit("branch_created", f"{branch.branch_slug} {branch.branch_name}")
    db.session.commit()
    flash(f"Branch {branch.branch_name} created. It starts empty: no products, stock or money yet.", "success")
    return _back_to_branches()


@bp.route("/branches/<slug>/edit", methods=["POST"])
@require_role(Role.ADMIN)
def branch_edit(slug):
    from app.utils import branches

    company = current_user.business
    branch = branches.find(company, slug) if not company.is_branch else None
    if branch is None:
        abort(404)
    try:
        branches.rename(company, branch, name=request.form.get("name"), slug=request.form.get("slug"),
                        address=request.form.get("address"), phone=request.form.get("phone"))
    except branches.BranchError as exc:
        db.session.rollback()
        flash(str(exc), "error")
        return _back_to_branches()
    audit("branch_changed", f"{branch.branch_key} {branch.branch_label}")
    db.session.commit()
    flash(f"Branch {branch.branch_label} saved.", "success")
    return _back_to_branches()


@bp.route("/branches/<slug>/delete", methods=["POST"])
@require_role(Role.ADMIN)
def branch_delete(slug):
    """Delete a branch and everything in it. Its short name is typed again to be sure."""
    from app.utils import branches

    company = current_user.business
    branch = branches.find(company, slug) if not company.is_branch else None
    if branch is None:
        abort(404)
    if branch.id == company.id:
        flash("The main branch can't be deleted.", "error")
        return _back_to_branches()
    if (request.form.get("confirm") or "").strip().lower() != branch.branch_key:
        flash(f"Type {branch.branch_key} to delete the branch {branch.branch_label}.", "error")
        return _back_to_branches()
    name = branch.branch_label
    branches.delete(company, branch)
    audit("branch_deleted", f"{slug} {name}")
    db.session.commit()
    flash(f"Branch {name} was deleted with everything in it.", "success")
    return _back_to_branches()
