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
from app.utils.timezones import choices, name_for, valid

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
    from app.routes.business.sales.orders import credit_terms
    from app.utils.money import major_number

    share, most = credit_terms(business)
    return render_template("business/settings/index.html", page_title="Settings", page_detail="logo, contact details and currency",
                           credit={"share": share, "most": most, "most_text": major_number(most, business.currency)},
                           business=business, form=form, details=details, logo_error=logo_error,
                           locked=business.currency_locked, can_currency=current_user.has_role(CURRENCY_ROLE),
                           zones=choices(), zone=name_for(current_user), zone_set=bool(business.timezone),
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
    An empty box keeps CountWellOne's colour for that one."""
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
          else "CountWellOne's colours are back.", "success")
    return redirect(url_for("settings.index") + "#colors")


@bp.route("/timezone", methods=["POST"])
@require_role(CURRENCY_ROLE)
def timezone():
    """The business's time zone, one for everyone (administrators only): records are dated, and clocks shown, in it."""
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


@bp.route("/known-customers", methods=["POST"])
@require_role(CURRENCY_ROLE)
def known_customers():
    """What a known customer may leave to pay later, for the company and all its branches: a share of each order
    and the most they may owe in all (sales/orders.py check_credit)."""
    from app.utils.money import AmountError, fmt, parse

    company, cur = current_user.business.company, current_user.business.currency
    share = (request.form.get("share") or "").strip()
    try:
        most = parse(request.form.get("most"), cur)
    except AmountError:
        most = -1
    if not share.isdigit() or not 0 <= int(share) <= 100 or most < 0:
        flash("Write a share from 0 to 100 % and an amount of 0 or more.", "error")
        return redirect(url_for("settings.index") + "#knowncustomers")
    company.credit_share, company.credit_most = int(share), most
    audit("business_known_customers", f"{share}% {most}")
    db.session.commit()
    flash(f"Known customers can now leave at most {share}% of an order to pay later, and owe at most "
          f"{fmt(most, cur, True)} in all." if int(share) and most else
          "Known customers now pay every order in full.", "success")
    return redirect(url_for("settings.index") + "#knowncustomers")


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
    flash("Your logo is saved. Everyone in the business now sees it instead of CountWellOne's, and it is on your reports.",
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
        flash("Logo removed: CountWellOne's logo is shown again.", "success")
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
           title="You can use the CountWellOne desktop app",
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
        flash("This business works online only. To work offline, contact the CountWellOne team.", "error")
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

    from app.models import Product
    from app.routes.business.stock.types import all_types
    from app.utils.branch_access import family_ids

    company = business.company
    rates = for_business(TaxRate, business.id).order_by(TaxRate.position, TaxRate.id).all()
    kinds = all_types(company.id)
    used = dict(db.session.query(Product.type_id, db.func.count(Product.id))
                .filter(Product.business_id.in_(family_ids(company)), Product.type_id.isnot(None))
                .group_by(Product.type_id).all())
    untyped = (Product.query.filter(Product.business_id.in_(family_ids(company)), Product.type_id.is_(None)).count())
    return {"tax_rates": rates, "countries": taxes.country_choices(), "country_presets": taxes.presets(business.country_code),
            "added_countries": [k for k in taxes.COUNTRIES if taxes.added_by_default(k)],
            "product_types": kinds, "type_counts": used, "untyped_products": untyped,
            "starter_types": taxes.starter_types(company.country_code) if not kinds else []}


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
    business.tax_added = business.vat_registered and request.form.get("tax_added") == "1"
    business.receipt_footer = footer or None
    added = taxes.start(business) if business.vat_registered else 0
    from app.routes.business.stock.types import retax_all
    retax_all(business)                              # (registered or not: each type's products take that tax)
    audit("business_receipts", f"{code} vat={'on' if business.vat_registered else 'off'}"
                               f"{' added' if business.tax_added else ''}")
    db.session.commit()
    if business.vat_registered:
        how = "added on top of each price" if business.tax_added else "inside each price"
        flash(f"Saved. Receipts now show the tax {how}. Your country's usual rates were added below: check them with "
              "your tax office." if added else f"Saved. Receipts now show the tax {how}.", "success")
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
        from app.routes.business.stock.types import retax_all
        retax_all(business)
        audit("tax_rate_deleted", label)
        db.session.commit()
        flash(f"{label} removed. Its products now use the default rate; past receipts don't change.", "success")
        return _back_to_tax()
    if action == "default" and rate is not None:
        for other in for_business(TaxRate, business.id).all():
            other.is_default = other.id == rate.id
        from app.routes.business.stock.types import retax_all
        db.session.flush()
        retax_all(business)                          # the taxable types' products take the new default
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


@bp.route("/product-types", methods=["POST"])
@require_role(CURRENCY_ROLE)
def product_types():
    """Product types (one list for the company): add one, tick or untick tax exempt, rename, remove, or add the
    country's starting list. A change of tick re-taxes that type's products (new sales; past receipts don't change)."""
    from sqlalchemy import func

    from app.models import Product, ProductType
    from app.routes.business.stock import types
    from app.utils import taxes
    from app.utils.branch_access import family_ids
    from app.utils.tenant import for_business

    company = current_user.business.company
    action = request.form.get("action") or "save"
    found = None
    if (request.form.get("id") or "").isdigit():
        found = for_business(ProductType, company.id).filter(ProductType.id == int(request.form["id"])).first()
        if found is None:
            flash("That product type no longer exists.", "error")
            return _back_to_tax()
    if action == "starter":
        have = {t.name.lower() for t in types.all_types(company.id)}
        added = 0
        for name, exempt, note in taxes.starter_types(company.country_code):
            if name.lower() not in have:
                db.session.add(ProductType(business_id=company.id, name=name, tax_exempt=exempt, note=note,
                                           position=len(have) + added))
                added += 1
        audit("product_types_starter", f"{company.country_code} +{added}")
        db.session.commit()
        flash(f"{added} product types added: check the ticks against RRA's current list.", "success")
        return _back_to_tax()
    if action == "delete" and found is not None:
        n = Product.query.filter(Product.business_id.in_(family_ids(company)), Product.type_id == found.id).count()
        if n:
            flash(f"{found.name} is the type of {n:,} product{'s' if n != 1 else ''}: give them another type first "
                  "(Stock → Price).", "error")
            return _back_to_tax()
        audit("product_type_deleted", found.name)
        db.session.delete(found)
        db.session.commit()
        flash(f"{found.name} removed.", "success")
        return _back_to_tax()
    if action == "exempt" and found is not None:
        found.tax_exempt = request.form.get("tax_exempt") == "1"
        types.retax(company, found)
        audit("product_type_exempt", f"{found.name} {found.tax_exempt}")
        db.session.commit()
        flash(f"{found.name}: {'tax exempt' if found.tax_exempt else 'with VAT'}. Its products' new sales follow; "
              "past receipts don't change.", "success")
        return _back_to_tax()
    # add or rename
    name = " ".join((request.form.get("name") or "").split())[:60]
    if not name:
        flash("Name the product type, e.g. Fresh vegetables.", "error")
        return _back_to_tax()
    same = for_business(ProductType, company.id).filter(func.lower(ProductType.name) == name.lower()).first()
    if same is not None and same is not found:
        flash(f"There is already a type called {same.name}.", "error")
        return _back_to_tax()
    if found is None:
        found = ProductType(business_id=company.id, name=name, position=len(types.all_types(company.id)),
                            tax_exempt=request.form.get("tax_exempt") == "1")
        db.session.add(found)
        db.session.flush()
        types.retax(company, found)
    found.name = name
    audit("product_type_saved", name)
    db.session.commit()
    flash(f"Saved: {name}.", "success")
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
