"""CountWell Personal: one package per page (auth, dashboard, accounts, transactions, loans, properties, goals,
insights, journal, notifications, settings), all inside the "personal" blueprint. Sign-in is at /private; signed-in
pages live under the username (/jean.habimana/accounts, filled in by app/utils/workspace.py)."""
from datetime import date, datetime

from flask import Blueprint
from markupsafe import Markup

from app.utils.timezones import personal_today

PAGES = ("auth", "dashboard", "accounts", "transactions", "loans", "properties", "goals", "insights", "journal",
         "notifications", "settings")

bp = Blueprint("personal", __name__)        # each page sets its own address (auth: /private, the rest: /<username>)


def _short_date(value):
    """'2026-11-07' -> 'Nov 7'."""
    try:
        d = datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except (ValueError, TypeError):
        return value
    return f"{d:%b} {d.day}"   # d.day, not "%-d": that format fails on Windows


def register(app):
    """Called by create_app(): the personal blueprints and their template helpers."""
    from importlib import import_module

    from flask import request

    from app.models.personal.finance import FINANCIAL_CATEGORIES, AccountType, RecurringFrequency
    from app.utils import currency
    from app.utils.rich_text import body_to_html

    if not bp._blueprints:                                    # once: the pages go inside "personal"
        for page in PAGES:
            bp.register_blueprint(import_module(f"app.routes.personal.{page}").bp)
    app.register_blueprint(bp)
    currency.register(app)
    app.add_template_filter(_short_date, "beautifydate")
    app.add_template_filter(lambda body: Markup(body_to_html(body)), "journal_html")   # an entry, safe to show
    app.add_template_filter(body_to_html, "journal_edit_html")                         # the same, to fill the editor

    @app.before_request
    def remember_the_time_zone():
        """The browser says which time zone it is in (the cw_tz cookie, personal/_base.html): kept on the person, so
        their "today" (scheduled transactions, the goal's pace, reminders) is their own day, not the server's."""
        if "personal" not in request.blueprints:
            return None
        from flask_login import current_user

        from app.extensions import db
        from app.utils.timezones import valid

        name = (request.cookies.get("cw_tz") or "")[:64]
        if (getattr(current_user, "kind", "") == "personal" and name and name != current_user.timezone
                and valid(name)):
            current_user.timezone = name
            db.session.commit()
        return None

    @app.context_processor
    def personal_context():
        if "personal" not in request.blueprints:
            return {}
        return dict(currencies=list(currency.RATES), types=AccountType.values(), today=str(personal_today()),
                    base=currency.base_currency(), financial_categories=FINANCIAL_CATEGORIES,
                    recc_freq=RecurringFrequency.values(),
                    open_modal=None, error=None)
