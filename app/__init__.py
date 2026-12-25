import os

from flask import Flask, redirect, render_template, request, url_for
from flask_login import current_user

from config import BASE_DIR, DEV_SECRET, ON_VERCEL, config_by_name, config_name as default_config_name


def trusted_hosts(app_url, env=None):
    """The host names this site answers to: APP_URL's, ALLOWED_HOSTS (comma-separated: a custom domain) and the
    addresses Vercel gives each deployment. [] when none is known (then every host is accepted)."""
    from urllib.parse import urlsplit

    env = os.environ if env is None else env
    names = [urlsplit(app_url).hostname if app_url else None]
    names += [h.strip() for h in (env.get("ALLOWED_HOSTS") or "").split(",")]
    names += [env.get(k) for k in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")]
    out = []
    for name in names:
        name = (name or "").strip().lower().split(":")[0]
        if name and name not in ("localhost", "127.0.0.1") and name not in out:
            out.append(name)
    return out


def create_app(config_name=None):
    config_name = config_name or default_config_name()
    # public/static: served by Vercel's CDN, and by Flask at /static/… locally.
    app = Flask(__name__, instance_relative_config=True, static_url_path="/static",
               static_folder=os.path.join(BASE_DIR, "public", "static"))
    app.config.from_object(config_by_name[config_name])

    if config_name == "production":
        if app.config["SECRET_KEY"] == DEV_SECRET:
            raise RuntimeError("Set a strong SECRET_KEY environment variable before running in production.")
        if len(app.config["SECRET_KEY"]) < 32:
            app.logger.warning("SECRET_KEY is shorter than 32 characters: use a long random one "
                               "(python -c \"import secrets; print(secrets.token_hex(32))\").")
        if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
            raise RuntimeError("Set DATABASE_URL to a PostgreSQL database: an SQLite file is lost on every restart "
                               "of a cloud server.")
        # Behind Vercel (or any proxy): trust its X-Forwarded-Proto/Host, so links in emails use https://your-site
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        # …but only for the site's own addresses: a request naming another host gets 400, so a forged Host (or
        # X-Forwarded-Host) can never put someone else's address into a password-reset or invitation link.
        hosts = trusted_hosts(app.config.get("APP_URL"))
        if hosts:
            app.config["TRUSTED_HOSTS"] = hosts
        else:
            app.logger.warning("Set APP_URL (or ALLOWED_HOSTS) so only the site's own address is accepted.")
    if not ON_VERCEL:
        os.makedirs(app.instance_path, exist_ok=True)       # the SQLite file on your computer (read-only on Vercel)

    from app.extensions import csrf, db, login_manager, migrate
    from app import models  # noqa: F401  (registers models with SQLAlchemy)
    from app.utils import txno
    txno.register()                           # S-INV-12, INC-…: every record gets a transaction number

    db.init_app(app)
    from app.utils import search as _search  # noqa: F401 - SQLite gets the trigram functions of pg_trgm
    from app.utils import perf
    perf.init_app(app, db)                    # Server-Timing on every page; slow pages written to the log
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    @app.before_request
    def _schema_first():
        from app.utils.schema import ensure_up_to_date
        ensure_up_to_date(app)                # new tables and columns of this version, once per server instance

    from app.utils import platform_settings
    platform_settings.init_app(app)           # Platform → Settings: contact, prices, social media over .env (each minute)

    from app.routes import api
    api.init_app(app)                         # /api/v1/… (the desktop app): the token is checked before anything else

    @login_manager.user_loader
    def load_user(user_id):
        """One sign-in for all of CountWellOne: "12" is business user 12, "p:12" is personal user 12."""
        if str(user_id).startswith("p:"):
            person = db.session.get(models.PersonalUser, int(user_id[2:]))
            return person if person and not person.switched_off else None     # switched off: signed out
        from sqlalchemy.orm import joinedload

        # the business comes in the same database question: every page needs it (is_active, the top bar …)
        user = db.session.get(models.User, int(user_id), options=[joinedload(models.User.business)])
        if user is not None and not user.is_active:
            # switched off while signed in (Employees → Inactive): signed out now, and told why once
            from flask import flash, session
            session.pop("_user_id", None)
            flash(user.off_reason, "error")
            return None
        return user

    from app.utils import workspace          # /<business username>/… for signed-in business pages
    workspace.register(app)                   # (before the blueprints: their addresses use <biz:biz>)
    from app.utils import one_device
    one_device.init_app(app)                  # one device per person: a new sign-in signs the others out
    from app.utils import branch_access
    branch_access.register(app)               # branches: which one after signing in; rows still allowed (branch_access.py)
    _register_blueprints(app)
    from app.utils import ratelimit
    ratelimit.init_app(app)              # one computer can't try sign-ins, codes or emails without end
    from app.utils import session_guard
    session_guard.init_app(app)          # signed out after 60 minutes without activity (business, personal, platform)
    from app.utils import live
    live.init_app(app)                   # open pages load again by themselves when something changed (app/utils/live.py)
    from app.routes.pwa import home_screen
    app.jinja_env.globals["home_screen"] = home_screen
    from app.utils import fx
    fx.init_app(app)
    from app.utils import submit_once
    submit_once.init_app(app)            # a form sent twice (double tap, slow network) is saved once                     # CountWell Personal: today's exchange rates (refreshed once a day)
    from app.utils import offline_lock
    offline_lock.init_app(app)           # one person works offline (desktop app): everyone else only views
    from app.utils import i18n
    i18n.init_app(app)                   # English (default) and French — on the pages only
    _register_template_helpers(app)
    _register_error_pages(app)

    from app.cli import register_cli
    register_cli(app)

    def landing():
        """The public page that explains CountWellOne to people who aren't signed in."""
        from flask import render_template

        from app.routes.site import site_context
        from app.models import BlogPost
        from app.routes.site import cover_url
        return render_template("landing.html", page_title="Run your business with CountWellOne",
                               stories=BlogPost.published().limit(3).all(), cover_url=cover_url, **site_context())

    @app.route("/signin")
    def choose():
        """Business, personal or platform sign-in (the landing page's "Sign in" comes here)."""
        return render_template("auth/choose.html", step=None, page_title="Sign in",
                               personal_url=url_for("personal.auth.login"))

    @app.route("/about")
    def about():
        """The landing page, also for people who are signed in."""
        return landing()

    @app.route("/")
    def home():
        """Not signed in: the landing page. Signed in: Dashboard for managers and admins, Orders for staff, Org chart for
        view-only, Audit jobs for auditors."""
        if not current_user.is_authenticated:
            return landing()
        if getattr(current_user, "kind", "") == "personal":
            return redirect(url_for("personal.dashboard.index"))
        if current_user.has_role(models.Role.MANAGER):
            return redirect(url_for("dashboard.index"))
        if current_user.has_role(models.Role.STAFF):
            return redirect(url_for("sales.index"))
        if current_user.is_auditor:
            return redirect(url_for("audit_jobs.index"))          # auditors: only their audit jobs
        return redirect(url_for("org.index"))

    @app.route("/csp-report", methods=["POST"])
    def csp_report():
        """What a browser would have blocked under CSP_WATCHED: one short line in the log (at most 60 per 10 minutes
        per visitor, app/utils/ratelimit.py). Nothing is stored."""
        import json

        try:
            body = json.loads(request.get_data(cache=False, as_text=True)[:4000] or "{}")
        except ValueError:
            body = {}
        r = body.get("csp-report") or body or {}
        if isinstance(r, list):                          # the newer Reporting API sends a list
            r = (r[0] or {}).get("body", {}) if r else {}
        app.logger.warning("CSP would block %s (%s) on %s", str(r.get("blocked-uri") or r.get("blockedURL") or "?")[:200],
                           str(r.get("violated-directive") or r.get("effectiveDirective") or "?")[:60],
                           str(r.get("document-uri") or r.get("documentURL") or "?")[:200])
        return "", 204

    csrf.exempt(csp_report)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=(), payment=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if response.mimetype == "text/html":
            # enforced: no framing, no plugins, no <base>, forms only to this site
            response.headers.setdefault("Content-Security-Policy", CSP_ENFORCED)
            # report-only for now (logged at /csp-report): enforce once the log stays quiet
            response.headers.setdefault("Content-Security-Policy-Report-Only", CSP_WATCHED)
        if request.is_secure:                            # https only, for a year, once a browser has seen it
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Don't let the browser cache signed-in pages, so Back after signing out can't show them.
        if request.endpoint != "static":
            try:
                signed_in = current_user.is_authenticated
            except Exception:  # noqa: BLE001  (the database failed this request: never break the answer too)
                _reset_session()
                signed_in = True
            if signed_in or request.blueprint in ("auth", "platform", "personal.auth") or request.endpoint == "choose":
                response.headers["Cache-Control"] = "no-store"
        return response

    return app


def _reset_session():
    """After a failed query the database transaction is aborted: roll it back, and forget the signed-in person loaded
    (or not) during it, so the error page can be drawn."""
    from flask import current_app, g

    from app.extensions import db

    try:
        db.session.rollback()
    except Exception:  # noqa: BLE001
        pass
    if "_login_user" not in g:          # not loaded yet: don't ask the (failing) database again, draw it signed out
        g._login_user = current_app.login_manager.anonymous_user()


# Content-Security-Policy (app.after_request security_headers)
CSP_ENFORCED = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'"
CSP_WATCHED = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
               "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
               "font-src 'self' data: https://cdnjs.cloudflare.com; "
               # logos and photos in a public Vercel Blob store: /media/logo/… redirects the browser there
               "img-src 'self' data: blob: https://*.public.blob.vercel-storage.com; media-src 'self' blob:; "
               "connect-src 'self'; worker-src 'self'; manifest-src 'self'; frame-src 'self' https://www.google.com; "
               "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'; report-uri /csp-report")


def _register_blueprints(app):
    from app.routes.business.auth import bp as auth_bp
    from app.routes.business.branches import bp as branches_bp
    from app.routes.business.dashboard import bp as dashboard_bp
    from app.routes.business.employees import bp as employees_bp
    from app.routes.business.finance import bp as finance_bp
    from app.routes.business.insights import bp as insights_bp
    from app.routes.business.notes import bp as notes_bp
    from app.routes.business.notifications import bp as notifications_bp
    from app.routes.business.org import bp as org_bp
    from app.routes.business.partners import bp as partners_bp
    from app.routes.business.proofs import bp as proofs_bp
    from app.routes.platform import bp as platform_bp
    from app.routes.business.sales import bp as sales_bp
    from app.routes.business.seen import bp as seen_bp
    from app.routes.business.settings import bp as settings_bp
    from app.routes.business.documents import bp as documents_bp
    from app.routes.business.stock import bp as stock_bp
    from app.routes.business.manufacture import bp as manufacture_bp
    from app.routes.business.surveys import bp as surveys_bp, public_bp as survey_public_bp
    from app.routes.business.audits import bp as audits_bp, jobs_bp as audit_jobs_bp
    from app.routes.business.workreports import bp as workreports_bp
    from app.routes.business.todo import bp as todo_bp
    from app.routes.business.media import bp as media_bp
    from app.routes.business.messages import bp as messages_bp
    from app.routes.business.reports import bp as reports_bp
    from app.routes.pwa import bp as pwa_bp
    from app.routes.api import bp as api_bp
    from app.routes.downloads import bp as downloads_bp
    from app.routes.site import bp as site_bp

    for bp in (auth_bp, dashboard_bp, sales_bp, finance_bp, stock_bp, employees_bp, org_bp, partners_bp, proofs_bp, notes_bp, notifications_bp,
               platform_bp, seen_bp, settings_bp, documents_bp, surveys_bp, survey_public_bp, audits_bp, audit_jobs_bp, workreports_bp, todo_bp, media_bp, reports_bp, pwa_bp,
               messages_bp, api_bp, downloads_bp, branches_bp, site_bp, manufacture_bp, insights_bp):
        app.register_blueprint(bp)

    from app.routes import personal          # CountWell Personal: /private/login, then /<username>/… (personal.accounts.index …)
    personal.register(app)


def _register_template_helpers(app):
    from app.routes.business.stock.returns import REASONS
    app.jinja_env.globals["return_reasons"] = REASONS          # Return pop-ups: why items come back (a list)
    from app.navigation import NAV_BY_KEY, NAV_CLOSED_COOKIE, nav_blocks, visible_nav
    from app.utils import ui

    ui.register(app)
    from app.utils import money
    money.register(app)                      # |amount, |short_amount, |major: the business's own currency
    from app.utils import mathfmt
    mathfmt.register(app)                    # |math: formulas in the Notes (fractions, Σ, subscripts)

    _static_versions(app)
    from app.routes.business.media import logo_url, photo_url
    app.jinja_env.globals.update(logo_url=logo_url, photo_url=photo_url)   # business logo, profile pictures
    from app.utils.desktop_seats import may_use as desktop_access
    app.jinja_env.globals.update(desktop_access=desktop_access)            # Download for Windows in the profile
    from app.utils.timezones import name_for
    app.jinja_env.globals.update(zone_name=name_for)                       # the business's time zone (Profile)
    from app.utils.greeting import greeting
    app.jinja_env.globals.update(greeting=greeting)                        # the dashboard's line for the time of day
    from app.utils.colors import css_vars
    app.jinja_env.globals.update(business_colors=css_vars)                 # a business's own colours (Settings)

    # the shell's counts (notifications, sidebar) are cached a few seconds per person; any form sent refreshes them
    shell_cache, locked_currency = {}, set()
    app.extensions["cw_shell_cache"] = shell_cache            # (messages forgets a person's counts once read)
    shell_seconds = 0 if app.config.get("TESTING") else app.config.get("SHELL_SECONDS", 20)

    @app.after_request
    def _recount_after_changes(response):
        if request.method not in ("GET", "HEAD") and current_user and current_user.is_authenticated:
            shell_cache.pop((getattr(current_user, "kind", ""), current_user.id), None)
        return response

    @app.context_processor
    def inject_shell():
        # current_user is None outside a page request (e.g. an email rendered from a `flask` command)
        if current_user is None or not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
            return {}
        from time import monotonic

        from app.models import Role
        from app.routes.business.seen.services import shell_counts

        key, now = ("business", current_user.id), monotonic()
        counts = shell_cache.get(key)
        if counts is None or counts[0] < now:
            counts = (now + shell_seconds, *shell_counts(current_user, current_user.has_role(Role.ADMIN)))   # (one question)
            if shell_seconds:
                if len(shell_cache) > 5000:
                    shell_cache.clear()
                shell_cache[key] = counts
        business = current_user.business
        if business.id not in locked_currency and business.currency_locked:
            locked_currency.add(business.id)          # locked once is locked for good: no need to check again
        return {
            # the company (name, username, logo, colours: one for all its branches) and the branch the person is in
            "current_business": business.company,
            "current_branch": business,
            "nav": nav_blocks(visible_nav(current_user), request.cookies.get(NAV_CLOSED_COOKIE, "").split(","),
                              counts[2]),
            "nav_by_key": NAV_BY_KEY,
            "unread_notifications": counts[1],
            "unread_messages": counts[3] if len(counts) > 3 else 0,
            # {"module key": number} next to a sidebar item: sales and purchases an administrator hasn't seen yet
            "nav_badges": counts[2],
            # Everyone sees a reminder on every page until the currency is confirmed (or locked by a first record)
            "currency_pending": business.id not in locked_currency,
            # …and the time zone (records are dated in it): until an administrator sets it, the browser's is used
            "zone_pending": not business.timezone,
        }


# Every error a visitor can meet, in plain words, with what to do next.
ERRORS = {
    400: ("This request didn't make sense", "Something in the link or the form was wrong or incomplete. Go back and try again.", "warn"),
    401: ("Please sign in", "You need to be signed in to open this page.", "lock"),
    403: ("You don't have access to this page", "Your role doesn't include this page. Ask your business administrator if you need access.", "lock"),
    404: ("Page not found", "The page may have moved or been deleted, or the link has a typo.", "search"),
    405: ("That can't be done this way", "This address doesn't take that kind of request. Use the buttons on the page instead of typing the address.", "warn"),
    408: ("That took too long", "The page waited too long for your browser. Check your connection and try again.", "clock"),
    409: ("Someone changed this at the same time", "The record changed while you were working on it. Reload the page and try again.", "refresh"),
    410: ("This is gone for good", "What you are looking for was removed and won't come back.", "x"),
    413: ("That file is too big", "Upload files of up to 4 MB at a time (PDFs in CountWell Personal: 3 MB each).", "file"),
    415: ("That kind of file isn't accepted", "Upload a PDF, a picture, or a Word, Excel, CSV or text file.", "file"),
    422: ("Some details need fixing", "Check the form: the boxes in red say what to change.", "warn"),
    429: ("Too many tries", "Please wait a minute before trying again. This protects your account.", "clock"),
    500: ("Something went wrong on our side", "Nothing you did caused this. Try again in a moment; if it keeps happening, contact the CountWellOne team.", "tool"),
    502: ("CountWellOne can't be reached right now", "The server didn't answer in time. Try again in a moment.", "tool"),
    503: ("CountWellOne is being updated", "We'll be back in a few minutes. Your data is safe.", "tool"),
    504: ("CountWellOne took too long to answer", "Try again in a moment. If you were saving, check whether it was saved before trying again.", "clock"),
}
CSRF_ERROR = ("This page expired", "The form was open for a long time or in another tab, so for your safety it can't be "
              "sent. Reload the page and do it again.", "refresh")


def _register_error_pages(app):
    from flask import jsonify, request
    from flask_wtf.csrf import CSRFError

    def own_area():
        """"business" or "personal" when the address is the signed-in person's own (/<their business>/…,
        /<their username>/…); else None: another area's error page (/altar/…, someone else's address) never shows
        who is signed in here."""
        kind = getattr(current_user, "kind", "") if current_user.is_authenticated else ""
        path = request.path.lower()
        try:
            if kind == "business":
                home = current_user.business.company.username
            elif kind == "personal":
                home = current_user.username
            else:
                return None
        except Exception:  # noqa: BLE001
            return None
        return kind if home and (path == f"/{home}" or path.startswith(f"/{home}/")) else None

    def render_error(code, title, detail, icon_name):
        if code >= 500:
            _reset_session()                  # a failed query leaves the transaction aborted: start clean to draw the page
        # Pages that call the server from JavaScript (seen marks, keep-alive …) get JSON, not a whole page
        if request.accept_mimetypes.best == "application/json" or request.is_json:
            return jsonify(error=title, detail=detail, status=code), code
        try:
            own = own_area()
            if own == "personal":                                                # inside the CountWell Personal layout
                return render_template("personal/error.html", code=code, title=title, text=detail), code
            return render_template("errors/error.html", code=code, title=title, detail=detail, icon_name=icon_name,
                                   page_title=title, own_area=own), code
        except Exception:                                 # the error page itself failed (database down …): plain text
            app.logger.exception("error page %s could not be drawn", code)
            return f"{code} — {title}. {detail}", code, {"Content-Type": "text/plain; charset=utf-8"}

    from sqlalchemy.exc import ProgrammingError

    @app.errorhandler(ProgrammingError)
    def old_database(e):
        """A table or column the code expects is missing: the database was made by an older version."""
        if "does not exist" in str(getattr(e, "orig", e)):
            app.logger.error("The database is from an older version (%s). CountWellOne expects an empty database: "
                             "empty it (Neon → SQL Editor: DROP SCHEMA public CASCADE; CREATE SCHEMA public;) and "
                             "the next visit makes the tables.", str(getattr(e, "orig", e)).splitlines()[0])
        else:
            app.logger.exception("Database error")
        return render_error(500, *ERRORS[500])

    from sqlalchemy.exc import IntegrityError, OperationalError

    def at_the_same_time(e):
        """Two people saving the same thing at the same moment (a name taken a second ago, a deadlock between two
        orders): nothing was saved. Say so and let them try again instead of an error page."""
        from flask import flash, jsonify, redirect

        from app.extensions import db

        db.session.rollback()
        text = str(getattr(e, "orig", e))
        if isinstance(e, OperationalError) and not any(w in text for w in ("deadlock", "could not serialize",
                                                                             "database is locked")):
            app.logger.exception("Database error")
            return render_error(500, *ERRORS[500])
        app.logger.warning("Saved at the same time as someone else: %s", text.splitlines()[0] if text else e)
        message = "Someone else changed this at the same moment, so nothing was saved. Check it and try again."
        if request.path.startswith("/api/"):
            return jsonify(error="conflict", message=message), 409
        if request.method == "GET":                   # (never a redirect loop)
            return render_error(409, "Changed at the same moment", message, "refresh")
        flash(message, "error")
        back = request.referrer if request.referrer and request.referrer.startswith(request.host_url) else request.path
        return redirect(back, 303)

    app.register_error_handler(IntegrityError, at_the_same_time)
    app.register_error_handler(OperationalError, at_the_same_time)

    for code, (title, detail, icon_name) in ERRORS.items():
        app.register_error_handler(code, lambda e, c=code, t=title, d=detail, i=icon_name: render_error(c, t, d, i))
    def csrf_error(e):
        # an expired sign-in form: show the sign-in page again with a fresh form
        from flask import flash, redirect

        from app.utils.session_guard import LOGIN_ENDPOINTS

        if request.method == "POST" and request.endpoint in LOGIN_ENDPOINTS and not request.is_json:
            flash("The sign-in page was open too long. Please sign in again.", "info")
            return redirect(request.full_path.rstrip("?"), 303)
        return render_error(400, *CSRF_ERROR)

    app.register_error_handler(CSRFError, csrf_error)

    from app.utils.blobstore import BlobError

    def blob_error(e):                                # Vercel Blob not set up, or not reachable: nothing was saved
        from app.extensions import db

        db.session.rollback()
        app.logger.error("Vercel Blob: %s", e)
        return render_error(503, "Files can't be saved right now",
                            "The file storage isn't reachable, so nothing was saved. Try again in a moment; if it keeps "
                            "happening, contact the CountWellOne team.", "file")

    app.register_error_handler(BlobError, blob_error)

    from sqlalchemy.exc import StatementError

    def statement_error(e):                           # an upload that failed while saving comes wrapped like this
        if isinstance(getattr(e, "orig", None), BlobError):
            return blob_error(e.orig)
        from app.extensions import db

        db.session.rollback()
        app.logger.exception("database error")
        return render_error(500, *ERRORS[500])

    app.register_error_handler(StatementError, statement_error)


def _static_versions(app):
    """Every /static/… address gets ?v=<first characters of the file's hash>. The file can then be kept by browsers for
    a year (vercel.json sends "immutable"), and a new version of it has a new address, so nobody sees an old one."""
    import hashlib

    versions = {}
    # the version: the file's own hash when it is here, else the deploy (commit, or VERCEL_URL)
    deploy = (os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("VERCEL_DEPLOYMENT_ID")
              or os.environ.get("VERCEL_URL") or "")
    deploy = hashlib.sha1(deploy.encode()).hexdigest()[:10] if deploy else ""

    @app.url_defaults
    def add_version(endpoint, values):
        if endpoint != "static" or "filename" not in values or "v" in values:
            return
        name = values["filename"]
        if name not in versions:
            try:
                with open(os.path.join(app.static_folder, name), "rb") as f:
                    versions[name] = hashlib.sha1(f.read()).hexdigest()[:10]
            except OSError:
                versions[name] = None
        if versions[name]:
            values["v"] = versions[name]
        elif deploy:
            values["v"] = deploy
