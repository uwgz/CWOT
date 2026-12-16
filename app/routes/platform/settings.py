"""Platform → Settings: contact details, prices and social media pages, set here and never in .env
(app/utils/platform_settings.py; saved in app/models/platform_setting.py)."""
from flask import current_app, flash, g, redirect, render_template, request, url_for

import config
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required
from app.utils import platform_settings


def _render(problems=None, values=None, status=200):
    from app.utils import fx

    fx.load(force=True)
    cfg = current_app.config
    values = values or {s.key: cfg.get(s.key) or "" for s in platform_settings.SETTINGS}
    return render_template("platform/settings.html", page="settings", groups=platform_settings.GROUPS,
                           settings=platform_settings.SETTINGS, values=values, problems=problems or {},
                           currencies=config.BUSINESS_CURRENCIES,
                           payments_recorded=platform_settings.payments_recorded(),
                           # what is saved now (values can be what was just typed, when Save found a problem)
                           currency_now=str(cfg.get("SUBSCRIPTION_CURRENCY") or "").upper(),
                           rates_as_of=fx.as_of, cron_set=bool(cfg.get("CRON_SECRET")),
                           **_shared()), status


@bp.route("/settings")
@platform_required
def settings():
    return _render()


@bp.route("/settings", methods=["POST"])
@platform_required
def settings_save():
    problems, changed = platform_settings.save(request.form, g.platform_admin.email)
    if problems:
        values = {s.key: request.form.get(s.key, "") for s in platform_settings.SETTINGS}
        return _render(problems, values, 422)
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
