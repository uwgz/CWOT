"""The desktop app's JSON API (/api/v1/…), called from https://countwell.desktop.

  * Sign-in as on the website (business, password, emailed code), ending with a token sent as
    "Authorization: Bearer cw1_…". No cookies, so no CSRF token.
  * Only DESKTOP_ORIGINS may call it from a browser engine (CORS).
  * The website's rules apply: roles, one business's data, 60 minutes of inactivity, rate limits.

Errors: {"error": "short_code", "message": "Words for people"} with the HTTP status."""
from flask import Blueprint, current_app, g, jsonify, request

bp = Blueprint("api", __name__, url_prefix="/api/v1")

FIRST_PASSWORD = {"api.me", "api.change_password", "api.logout", "api.keepalive"}   # with a temporary password
PUBLIC = {"api.business", "api.password", "api.code", "api.resend", "api.health"}


def error(status, code, message, **extra):
    response = jsonify(error=code, message=message, **extra)
    response.status_code = status
    return response


def _allowed_origin():
    origin = request.headers.get("Origin", "")
    allowed = current_app.config.get("DESKTOP_ORIGINS", ())
    return origin if origin and origin in allowed else None


def authenticate():
    """Run first for every /api/ request (before the website's own checks): the person comes from the token only,
    never from a website cookie. Returns a response to stop the request, or None to go on."""
    from app.routes.api import tokens

    g._login_user = current_app.login_manager.anonymous_user()   # Flask-Login: no cookie sign-in on the API
    g.api_token = None
    if request.method == "OPTIONS":
        return current_app.make_default_options_response()     # CORS pre-flight (headers added below)
    if request.endpoint in PUBLIC or request.endpoint is None:
        return None
    row, problem = tokens.from_request()
    if row is None:
        return error(401, "signed_out", problem)
    g._login_user, g.api_token = row.user, row
    gone = no_desktop(row.user.business, row.user)
    if gone and request.endpoint != "api.logout":
        return error(401, "no_desktop", gone)       # the app signs out and shows why
    if row.user.must_change_password and request.endpoint not in FIRST_PASSWORD:
        return error(403, "must_change_password", "Choose your own password first.")
    if not request.headers.get("X-CW-Background"):                    # (not the app's own quiet refreshes)
        from app.utils.session_guard import note_seen
        note_seen(row.user, "app")                                    # Employees → Last seen, on the Windows app
    return None


def no_desktop(business, user=None):
    """None when the business has the Desktop app feature (and, given a person, they hold a code), else why not.
    Someone working offline may still send that session's work back."""
    if business is None:
        return None
    if user is not None and getattr(user, "is_auditor", False):
        return ("You are an auditor, so you don't have access to the Windows app. Please use a web browser to sign in "
                f"to {business.name}, with the same username and password.")
    if user is not None:
        from app.utils.offline_lock import active_session
        s = active_session(business.id)
        if s is not None and s.user_id == user.id:
            return None
    if not business.desktop_on:
        return (f"{business.name} doesn't have the CountWellOne desktop app this month. Use the website, or ask "
                "CountWellOne to turn it on.")
    if user is not None:
        from app.utils.desktop_seats import seat_of
        if seat_of(user) is None:
            return ("You don't have the desktop app yet. Use the website, or ask your administrator to give you one "
                    "of the business's desktop app codes (Settings → Desktop app).")
    return None


def cors(response):
    origin = _allowed_origin()
    if origin and request.path.startswith(bp.url_prefix + "/"):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-CW-Background, X-CW-Keep, X-CW-Offline, X-Requested-With"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Max-Age"] = "600"
    if request.path.startswith(bp.url_prefix + "/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def init_app(app):
    """Called by create_app right after Flask-Login, so it runs before every other check of a request."""
    from app.extensions import csrf

    @app.before_request
    def _api_first():
        if request.path.startswith(bp.url_prefix + "/"):
            return authenticate()
        return None

    app.after_request(cors)
    csrf.exempt(bp)


from app.routes.api import auth, bridge, dashboard, extras, inbox, library, me, offline, pages, people, reports, setup, todo  # noqa: E402,F401
