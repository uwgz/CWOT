"""The website's own forms, from the desktop app: the same form is run on the same page here, so every action
behaves exactly as on the website.

    POST /api/v1/web/<page>      fields as JSON (lists for repeated fields) or multipart (files)
    GET  /api/v1/web/<page>      files only: a product photo, location labels

Answer: {"ok", "status", "messages": [{"text", "tone"}], "errors": {"field": "…"}, "error", "json"}. Only pages in
ALLOWED, only the person's own business; the token stands in for the CSRF token."""
import re
import secrets

from flask import current_app, g, jsonify, request
from flask.signals import template_rendered
from flask_login import current_user
from itsdangerous import URLSafeTimedSerializer
from werkzeug.datastructures import MultiDict

from app.routes.api import bp, error

BRIDGED = "cw.bridged"        # in the environment of a website page run for the desktop app

# Pages the desktop app may post to (after /<business>/), and files it may fetch.
ALLOWED = [
    re.compile(p) for p in (
        r"^sales/new$", r"^sales/[^/]+/(edit|delete|payment|return)$", r"^stock/purchases/\d+/return$", r"^sales/[^/]+/payments/\d+/delete$",
        # Orders: change its step, paid; Partners; proof on orders, purchases and Finance entries
        r"^sales/[^/]+/status$", r"^partners/save$", r"^partners/\d+/(save|delete)$",
        r"^proofs/(order|purchase|transaction)/\d+$", r"^proofs/file/[0-9a-f]+/delete$",
        # AI suggests: agree to the terms (administrators), refresh, suppliers' delivery times
        r"^ai/(agree|refresh|delivery)$",
        r"^stock/buy$", r"^stock/[^/]+/(price|minimum|delete|rename|description)$",
        # Manufacturing (Settings → Manufacturing): recipes, Make, cancelling a run
        r"^manufacture/(recipe|recipe/delete|cancel|delete)$", r"^manufacture/make/[^/]+/([1-5]|restart)$", r"^stock/purchases/\d+/(edit|delete)$",
        r"^stock/move$", r"^stock/locations$", r"^stock/locations/delete$", r"^stock/locations/delete-empty$", r"^stock/locations/upload$",
        r"^stock/products/\d+/photos$", r"^stock/products/\d+/photos/[^/]+/delete$",
        r"^finance/(income|expense|salary|rental)$", r"^finance/entries/\d+/(edit|delete)$",
        r"^finance/salaries/\d+/(edit|delete)$",
        # Finance → Owners: money with owners who linked their CountWell Personal
        r"^finance/owners/(send|receive)$", r"^finance/owners/money/[^/]+/(confirm|refuse|undo)$",
        r"^finance/owners/money/[^/]+/undo/(agree|keep)$",
        r"^seen/(sale|purchase|transaction|salary)/\d+$", r"^messages/background$",
        # Reports → Financial goal (administrators)
        r"^reports/goal$", r"^reports/goal/end$", r"^reports/punch/\d+/(clock-out|delete)$",
        r"^reports/weekly/[^/]+/(reviewed|share|again)$",
    # Stock → Rentals, Finance → Cash position
    r"^stock/rentals$", r"^stock/rentals/\d+/(active|delete)$", r"^finance/cash$",
    # Employees and Org chart
    r"^employees/new$", r"^employees/[^/]+/(username|reset-password|status|edit|delete|offline)$",
    r"^org-chart/[^/]+/manager$",
    # Reports → Work reports
    r"^work-reports/new$", r"^work-reports/[^/]+$", r"^work-reports/[^/]+/(active|delete)$",
    r"^work-reports/[^/]+/step/(details|who|questions)$",
    r"^work-reports/r/[^/]+/delete$", r"^work-reports/file/[^/]+/delete$",
    # To do: add, change and delete tasks; tick, undo; a note or photo on a tick
    r"^todo/tasks$", r"^todo/tasks/[0-9a-f]+/(edit|delete|done|undo)$", r"^todo/done/\d+/note$",
    # Documents and Notes
    r"^documents/upload$", r"^documents/\d+/(edit|delete)$",
    r"^notes/quotes$", r"^notes/quotes/\d+/(edit|delete)$",
    # Surveys and Settings
    r"^surveys/audits/new$", r"^surveys/audits/[^/]+/(open|give|delete|apply|undo|reviewed)$",
    r"^surveys/audits/[^/]+/step/(details|check|stock|questions)$",
    r"^surveys/audits/[^/]+/lines/[^/]+/(correct|undo)$",
    r"^surveys/new$", r"^surveys/[^/]+/(open|new-link|delete)$", r"^surveys/[^/]+/step/(details|questions|share)$", r"^surveys/[^/]+/answers/\d+/delete$",
    r"^settings/(share|currency|colors|timezone|clock-in|manufacturing|known-customers|details|logo|logo/delete|offline|offline/end|desktop/give)$",
    # Settings → Receipts and tax, Branches (create, change, delete)
    r"^settings/(receipts|taxes|product-types|branches)$", r"^settings/branches/[^/]+/(edit|delete)$",
    r"^settings/owners/add$", r"^settings/owners/[^/]+/(approve|decline|end)$",
    # Documents → Payment details: add (then the emailed code), cancel, delete
    r"^documents/payment-details(/code|/cancel)?$", r"^documents/payment-details/\d+/delete$", r"^settings/owners/code(/resend|/cancel)?$",
    )
]
FILES = [re.compile(p) for p in (r"^stock/locations/labels\.pdf$", r"^stock/locations/example\.json$", r"^stock/products/\d+/photos/[^/]+\.jpg$",
                                 # Proof: the list of a line's files (JSON), and one file
                                 r"^proofs/(order|purchase|transaction)/\d+$", r"^proofs/file/[0-9a-f]+$",
                                 r"^messages/background\.jpg$", r"^reports/download$", r"^reports/data$", r"^reports/weekly/[^/]+/pdf$",
                                 r"^work-reports/file/[^/]+$", r"^documents/\d+/file$", r"^todo/done/\d+/photo/[0-9a-f]+\.jpg$",
                                 r"^surveys/[^/]+/excel$",
                                 r"^surveys/audits/[^/]+/(report\.(pdf|xlsx)|sheet\.pdf|signature\.png|photos/[^/]+\.jpg)$")]
# The person's own account (the /firm/account/… pages)
ACCOUNT = {"account/photo", "account/photo/delete"}
ERROR_KEYS = ("error", "line_error", "data_error", "tz_error", "logo_error", "making_error", "return_error")


def _form_data():
    """The fields (and files) sent by the app, as the website's form would send them."""
    data = MultiDict()
    if request.files or request.form:
        for key, values in request.form.lists():
            for v in values:
                data.add(key, v)
        for key, f in request.files.items(multi=True):
            data.add(key, (f.stream, f.filename or "file", f.mimetype))
        return data
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return data
    for key, value in body.items():
        for v in (value if isinstance(value, list) else [value]):
            data.add(str(key), "" if v is None else ("1" if v is True else "" if v is False else str(v)))
    return data


def _csrf(kept=None):
    """A form token and the website session that goes with it (Flask-WTF's own format), with what the app keeps
    between two steps (see KEEP)."""
    raw = secrets.token_hex(20)
    key = current_app.config.get("WTF_CSRF_SECRET_KEY") or current_app.secret_key
    token = URLSafeTimedSerializer(key, salt="wtf-csrf-token").dumps(raw)
    session_cookie = current_app.session_interface.get_signing_serializer(current_app).dumps({**(kept or {}), "csrf_token": raw})
    return token, f"{current_app.config.get('SESSION_COOKIE_NAME', 'session')}={session_cookie}"


# what a page keeps in the session between two steps (an emailed code, wrong passwords) is kept by the app instead:
# signed, per person, for an hour, sent back as X-CW-Keep
KEEP_SALT = "cw-bridge-keep"


def _keep_key(name):
    return name == "confirm_code" or name.startswith("pw_fail:")


def _kept_in():
    from itsdangerous import BadSignature

    raw = request.headers.get("X-CW-Keep")
    if not raw:
        return {}
    try:
        data = URLSafeTimedSerializer(current_app.secret_key, salt=KEEP_SALT).loads(raw, max_age=3600)
    except BadSignature:
        return {}
    if not isinstance(data, dict) or data.get("uid") != current_user.get_id():
        return {}
    return {k: v for k, v in (data.get("keep") or {}).items() if _keep_key(k)}


def _kept_out(session):
    keep = {k: v for k, v in session.items() if _keep_key(k)}
    return URLSafeTimedSerializer(current_app.secret_key, salt=KEEP_SALT).dumps({"uid": current_user.get_id(), "keep": keep})


def _errors_of(context):
    """{field: message} from what the page drew after a problem: its forms' errors and its error messages."""
    from flask_wtf import FlaskForm

    found = {}
    for key, value in context.items():
        if isinstance(value, FlaskForm) and value.errors:
            prefix = value._prefix or ""
            for name, errs in value.errors.items():
                if errs and name != "csrf_token":
                    msg = errs[0] if isinstance(errs[0], str) else str(errs[0])
                    found.setdefault(name[len(prefix):] if prefix and name.startswith(prefix) else name, msg)
        elif key in ERROR_KEYS and isinstance(value, str) and value:
            found.setdefault(key, value)
        elif key == "errors" and isinstance(value, dict):          # Work reports: {question id: message, "_": …}
            for name, msg in value.items():
                if isinstance(msg, str) and msg:
                    found.setdefault("error" if name == "_" else f"q_{name}", msg)
    return found


def _run(path, method):
    user = current_user._get_current_object()
    if path in ACCOUNT:
        target = f"/firm/{path}"
    else:
        target = f"/{user.business.username}/{path}"
    data = _form_data() if method == "POST" else None
    headers = {"Accept": "text/html"}
    kept = _kept_in()
    if method == "POST":
        token, cookie = _csrf(kept)
        data["csrf_token"] = token
        headers["Cookie"] = cookie
        if request.headers.get("X-Requested-With"):
            headers["X-Requested-With"] = request.headers["X-Requested-With"]
        if request.headers.get("X-CW-Offline"):         # what the offline person did, sent back (offline_lock.py)
            headers["X-CW-Offline"] = request.headers["X-CW-Offline"]
    captured = []

    def remember(sender, template, context, **extra):
        captured.append(context)

    app = current_app._get_current_object()
    template_rendered.connect(remember, app)
    try:
        # BRIDGED (request environment only): the person was already checked by the token
        with app.test_request_context(target, method=method, data=data, headers=headers,
                                      environ_overrides={BRIDGED: True},
                                      query_string=request.args.to_dict(flat=False) if method == "GET" else None):
            g._login_user = user                     # the same person, already checked by the token
            response = app.full_dispatch_request()
            from flask import session

            flashes = list(session.get("_flashes", []))
            extra = {"keep": _kept_out(session),
                     "location": response.headers.get("Location") if 300 <= response.status_code < 400 else None}
    finally:
        template_rendered.disconnect(remember, app)
    request.environ["cw.bridge"] = extra        # what the answer adds: see web()
    return response, flashes, captured


@bp.route("/web/<path:path>", methods=["GET", "POST"])
def web(path):
    path = path.strip("/")
    if request.method == "GET":
        if not any(p.match(path) for p in FILES):
            return error(404, "not_here", "This page isn't available in the desktop app.")
        response, flashes, captured = _run(path, "GET")
        if response.status_code >= 300:          # refused (e.g. stickers too big): the website's message, not its page
            text = next((m for cat, m in flashes if cat == "error"), None)
            if text is None:
                for context in captured:
                    found = _errors_of(context)
                    if found:
                        text = next(iter(found.values()))
                        break
            if response.status_code < 400 or text:
                return error(422 if response.status_code < 400 else response.status_code, "refused",
                             text or "That file couldn't be made.")
        return response
    if path not in ACCOUNT and not any(p.match(path) for p in ALLOWED):
        return error(404, "not_here", "This isn't available in the desktop app: it opens on the website.")
    response, flashes, captured = _run(path, "POST")
    status = response.status_code
    messages = [{"text": text, "tone": "bad" if cat == "error" else ("info" if cat == "info" else "good")}
                for cat, text in flashes]
    errors = {}
    for context in captured:
        errors.update(_errors_of(context))
    body = None
    if response.is_json:
        body = response.get_json(silent=True)
    bad_flash = next((m["text"] for m in messages if m["tone"] == "bad"), None)
    ok = status < 400 and not errors and not bad_flash
    if status == 403:
        first = "That isn't part of your role."
    elif status == 404:
        first = "That record isn't there any more. Refresh the page."
    else:
        first = bad_flash or next(iter(errors.values()), None)
    result = {"ok": ok, "status": status, "messages": messages, "errors": errors, "error": None if ok else (first or "That couldn't be saved."),
              "json": body}
    # Employees → Add / Reset password: the sign-in details the page shows once (the person who did it sees them)
    shown = next((c["credentials"] for c in captured if c.get("credentials")), None)
    if shown:
        result["credentials"] = {k: shown.get(k) for k in ("title", "name", "username", "password", "access", "mail")}
    result.update(request.environ.get("cw.bridge") or {})
    out = jsonify(result)
    out.status_code = 200 if ok else (status if status >= 400 else 422)
    return out

