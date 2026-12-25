"""Signed-in pages live under a username: a business's (/onetransport/stock/) or a person's (/jean.habimana/loans).
Personal usernames have a dot, business ones never do.

Sign-in starts at /firm/login (or /private/login), then moves to the business's own address (/onetransport/login/,
…/login/code/, …/login/forgot/). After that url_for fills in the username; another business's address sends you to
your own (or 404 for a post); /firm/<page> links (emails, notifications) send you to /<your business>/<page>."""
import re

from flask import abort, g, redirect, request, session, url_for
from flask_login import current_user
from werkzeug.routing import BaseConverter

from config import BUSINESS_PREFIX

# The first part of a business page's address after /<biz>/ (what /firm/<page>… may point to)
SIGN_IN_PAGES = {"workspace_login", "workspace_news", "workspace_code", "workspace_code_resend", "workspace_forgot", "workspace_reset"}
PAGES = ("dashboard", "sales", "stock", "finance", "employees", "org-chart", "documents", "reports", "notes", "notifications", "surveys", "seen", "work-reports", "settings", "todo")


class BusinessConverter(BaseConverter):
    """A business username in an address: 2–30 lowercase letters or numbers (so /favicon.ico never matches), never
    one of the first sign-in steps' words (/firm, /private, /altar: config.py), which no business can take."""

    regex = r"(?!(?:firm|private|altar)\b)[a-z0-9]{2,30}"


class PersonConverter(BaseConverter):
    """A CountWell Personal username in an address: letters with at least one dot (jean.habimana)."""

    regex = r"[a-z]+(?:\.[a-z]+)+"


def _personal_user():
    return current_user if (current_user and current_user.is_authenticated
                            and getattr(current_user, "kind", "") == "personal") else None


def own_person():
    user = _personal_user()
    return user.username if user else None


def _business_user():
    return current_user if (current_user and current_user.is_authenticated
                            and getattr(current_user, "kind", "") == "business") else None


def own_username():
    user = _business_user()
    return user.business.company.username if user else None       # a branch works at its company's address


def workspace_link(link):
    """'/firm/stock/?x=1' -> '/onetransport/stock/?x=1' for the signed-in business; anything else unchanged."""
    username = own_username()
    if not link or not username or not link.startswith(BUSINESS_PREFIX + "/"):
        return link
    rest = link[len(BUSINESS_PREFIX) + 1:]
    if rest.split("/", 1)[0].split("?", 1)[0] not in PAGES:
        return link
    return f"/{username}/{rest}"


def register(app):
    # reserved words (/download, /signin …) are never business addresses
    from app.models.business.business import RESERVED_USERNAMES

    words = sorted({"firm", "private", "altar", *RESERVED_USERNAMES}, key=len, reverse=True)
    BusinessConverter.regex = r"(?!(?:%s)\b)[a-z0-9]{2,30}" % "|".join(re.escape(w) for w in words)
    app.url_map.converters["biz"] = BusinessConverter
    app.url_map.converters["person"] = PersonConverter

    @app.url_defaults
    def add_business(endpoint, values):
        if "biz" in values or not endpoint or endpoint not in app.url_map._rules_by_endpoint:
            return                          # (an unknown endpoint: let url_for report it as usual)
        if not app.url_map.is_endpoint_expecting(endpoint, "biz"):
            return
        username = own_username() or g.get("url_biz")
        if username:
            values["biz"] = username

    @app.url_defaults
    def add_person(endpoint, values):
        if "person" in values or not endpoint or endpoint not in app.url_map._rules_by_endpoint:
            return
        if not app.url_map.is_endpoint_expecting(endpoint, "person"):
            return
        username = own_person() or g.get("url_person")
        if username:
            values["person"] = username

    @app.url_value_preprocessor
    def take_business(endpoint, values):
        # Always set (None when the address has none), so nothing is left over from another request
        g.url_biz = values.pop("biz", None) if values else None
        g.url_person = values.pop("person", None) if values else None

    @app.before_request
    def check_person():
        """The username in a CountWell Personal address must be the signed-in person's own."""
        wanted = g.get("url_person")
        user = _personal_user()
        if wanted is None or user is None or not user.username:
            return None            # not a personal page, or not signed in: @personal_login_required sends to sign in
        if wanted == user.username:
            return None
        if request.method in ("GET", "HEAD"):
            g.url_person = user.username
            rest = request.full_path[len(wanted) + 1:].rstrip("?")
            return redirect(f"/{user.username}{rest}")
        abort(404)

    @app.before_request
    def check_business():
        """The username in the address must be the signed-in person's business."""
        wanted = g.get("url_biz")
        user = _business_user()
        if wanted is None or request.endpoint in SIGN_IN_PAGES:
            return None            # not a business page, or one of its sign-in steps (/onetransport/login/…)
        if user is None:
            return _sign_in_to(wanted)
        mine = user.business.company.username
        if wanted == mine:
            return None
        if request.method in ("GET", "HEAD"):
            g.url_biz = mine
            rest = request.full_path[len(wanted) + 1:].rstrip("?")
            return redirect(f"/{mine}{rest}")
        abort(404)

    def _sign_in_to(username):
        """Signed out on /onetransport/…: skip the business step and ask for username and password, then go on to the
        page asked for (an unknown or switched-off business gets the first step)."""
        if request.method not in ("GET", "HEAD"):
            return None
        from app.models import Business
        from app.routes.business.auth.routes import PENDING_KEY

        from app.routes.business.auth.routes import login_address

        business = Business.find(username)
        if business is None:
            return redirect(url_for("auth.login"))
        session[PENDING_KEY] = business.id
        page = request.full_path.rstrip("?")
        wants_page = page.rstrip("/") != f"/{username}"          # /onetransport/stock/ -> back there after signing in
        return redirect(login_address(business, next=page if wants_page else None))

    def workspace_home(biz=None):
        """/onetransport/ -> your first page."""
        return redirect(url_for("home"))

    app.add_url_rule("/<biz:biz>/", "workspace_home", workspace_home)

    def workspace_login(biz=None):
        """/onetransport/login/: username and password for that business (app/routes/business/auth/routes.py)."""
        from app.routes.business.auth.routes import workspace_login as view
        return view()

    app.add_url_rule("/<biz:biz>/login/", "workspace_login", workspace_login, methods=["GET", "POST"])

    # The other sign-in steps of a business, also at its own address (app/routes/business/auth/routes.py)
    def _auth_view(name):
        def view(biz=None):
            from app.routes.business.auth import routes
            return getattr(routes, name)()
        return view

    app.add_url_rule("/<biz:biz>/login/news/", "workspace_news", _auth_view("news"))      # announcements (step 1½)
    app.add_url_rule("/<biz:biz>/login/code/", "workspace_code", _auth_view("code"), methods=["GET", "POST"])
    app.add_url_rule("/<biz:biz>/login/code/resend", "workspace_code_resend", _auth_view("resend_code"), methods=["POST"])
    app.add_url_rule("/<biz:biz>/login/forgot/", "workspace_forgot", _auth_view("forgot_password"), methods=["GET", "POST"])

    def workspace_reset(biz=None, token=""):
        from app.routes.business.auth.routes import reset_password
        return reset_password(token)

    app.add_url_rule("/<biz:biz>/login/reset/<token>", "workspace_reset", workspace_reset, methods=["GET", "POST"])

    # CountWell Personal: after /private/login (email and password), the code is at the person's address
    def _personal_view(name):
        def view(person=None):
            from app.routes.personal.auth import routes
            return getattr(routes, name)()
        return view

    app.add_url_rule("/<person:person>/login/news/", "personal_news", _personal_view("news"))   # announcements
    app.add_url_rule("/<person:person>/login/code/", "personal_code", _personal_view("code"), methods=["GET", "POST"])
    app.add_url_rule("/<person:person>/login/code/resend", "personal_code_resend", _personal_view("resend_code"),
                     methods=["POST"])

    def old_address(page, rest=""):
        """/firm/stock/… (notification links, emails) -> /<your business>/stock/…"""
        query = request.query_string.decode()
        old = f"{BUSINESS_PREFIX}/{page}/{rest}" + (f"?{query}" if query else "")
        user = _business_user()
        if user is None:
            return redirect(url_for("auth.login", next=old))
        code = 302 if request.method in ("GET", "HEAD") else 307     # 307 keeps a form post a post
        return redirect(workspace_link(old), code=code)

    # Only the page names match, so /firm/login, /firm/logout … keep their own rules (and their 405 for a wrong method)
    pages = "<any(" + ", ".join(f'"{p}"' for p in PAGES) + "):page>"
    for rule in (f"{BUSINESS_PREFIX}/{pages}/", f"{BUSINESS_PREFIX}/{pages}/<path:rest>"):
        app.add_url_rule(rule, "old_business_address", old_address, methods=["GET", "HEAD", "POST"])
