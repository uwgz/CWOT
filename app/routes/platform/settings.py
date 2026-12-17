"""Platform → Settings: contact details, prices and social media pages, set here and never in .env
(app/utils/platform_settings.py; saved in app/models/platform_setting.py)."""
from flask import current_app, flash, g, redirect, render_template, request, url_for

import config
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required
from app.utils import platform_settings


def _render(problems=None, values=None, status=200, open_group=None):
    from app.utils import fx

    fx.load(force=True)
    cfg = current_app.config
    saved_values = {s.key: cfg.get(s.key) or "" for s in platform_settings.SETTINGS}     # shown on the page
    values = values or saved_values                                   # in the pop-ups (what was typed, after a problem)
    return render_template("platform/settings.html", page="settings", groups=platform_settings.GROUPS,
                           settings=platform_settings.SETTINGS, values=values, saved_values=saved_values,
                           admin_named=g.platform_admin.full_name not in ("", "Platform administrator"),
                           problems=problems or {},
                           currencies=config.BUSINESS_CURRENCIES,
                           payments_recorded=platform_settings.payments_recorded(),
                           # what is saved now (values can be what was just typed, when Save found a problem)
                           currency_now=str(cfg.get("SUBSCRIPTION_CURRENCY") or "").upper(),
                           rates_as_of=fx.as_of, cron_set=bool(cfg.get("CRON_SECRET")),
                           **_shared(open_modal=f"settings-{open_group}" if open_group else None)), status


@bp.route("/settings")
@platform_required
def settings():
    return _render()


@bp.route("/settings", methods=["POST"])
@platform_required
def settings_save():
    """One part's Save, in its Change pop-up (Contact, Prices, Social media, Flora or AI suggests): only that part's
    settings are sent; the others stay as they are. A problem opens that pop-up again."""
    problems, changed = {}, []
    if "full_name" in request.form:                         # (Contact) the administrator's own name, top right
        name = " ".join(request.form["full_name"].split())[:120]
        if name and len(name) < 2:
            problems["full_name"] = "At least 2 letters, or empty for your username."
        elif (name or "Platform administrator") != g.platform_admin.full_name:
            g.platform_admin.full_name = name or "Platform administrator"
            changed.append("Your name")
    if not problems:
        problems, saved = platform_settings.save(request.form, g.platform_admin.email)
        changed += saved
        if problems:
            from app.extensions import db

            db.session.rollback()
    if problems:
        cfg = current_app.config
        values = {s.key: request.form.get(s.key, cfg.get(s.key) or "") for s in platform_settings.SETTINGS}
        group = request.form.get("group")
        return _render(problems, values, 422, open_group=group if group in {g[0] for g in platform_settings.GROUPS} else None)
    flash(f"Saved: {', '.join(changed)}." if changed else "Nothing changed.", "success" if changed else "info")
    return redirect(url_for("platform.settings"))


@bp.route("/settings/rates", methods=["POST"])
@platform_required
def settings_rates():
    """Fetch today's exchange rates for CountWell Personal now (the daily job does it by itself)."""
    from app.utils import fx

    n = fx.refresh(current_app)
    if n:
        flash(f"Exchange rates updated ({n} currencies).", "success")
    else:
        flash("The exchange rates could not be fetched just now; the ones in use stay. Try again later.", "error")
    return redirect(url_for("platform.settings"))
