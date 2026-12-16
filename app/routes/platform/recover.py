"""/altar/recover: the platform administrator's security questions, one per page, then "choose a new password".
Off unless all five answers are set; checked only at the end (answers kept hashed in the session); 3 wrong rounds
lock it 24 hours; every round is emailed; signing in still needs the emailed code."""
import hashlib
import hmac
import secrets
import time
import unicodedata
from datetime import datetime, timedelta

from flask import abort, current_app, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import PlatformAdmin
from app.models.login_code import LoginCode
from app.models.mixins import utcnow
from app.routes.platform import bp
from app.utils.mail import send_email
from app.utils.tokens import make_reset_token

# (setting, question, kind)
QUESTIONS = [
    ("PLATFORM_ADMIN_FIRST_NAME", "What is your first name?", "text"),
    ("PLATFORM_ADMIN_LAST_NAME", "What is your last name?", "text"),
    ("PLATFORM_ADMIN_DOB", "What is your date of birth?", "date"),
    ("PLATFORM_ADMIN_FAV_COUNTRY", "What is your favourite country?", "text"),
    ("PLATFORM_ADMIN_NICKNAME", "What is your nickname?", "text"),
]
TRIES, HOURS, ROUND_MINUTES = 3, 24, 15
KEY = "platform_recover"
DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d")


def recovery_on():
    return all((current_app.config.get(k) or "").strip() for k, _, _ in QUESTIONS)


def normal(kind, value):
    """What is compared: dates as YYYY-MM-DD; words without accents, capitals or extra spaces."""
    value = " ".join(str(value or "").split())
    if kind == "date":
        for f in DATE_FORMATS:
            try:
                return datetime.strptime(value, f).date().isoformat()
            except ValueError:
                pass
        return ""
    value = unicodedata.normalize("NFKD", value)
    return "".join(c for c in value if not unicodedata.combining(c)).casefold()


def _digest(i, value):
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"platform-recover:{i}:{value}".encode(), hashlib.sha256).hexdigest()


def _fails(admin):
    since = utcnow() - timedelta(hours=HOURS)
    return LoginCode.query.filter(LoginCode.kind == "recover", LoginCode.account_id == admin.id,
                                  LoginCode.created_at > since).count()


def _note_fail(admin):
    db.session.add(LoginCode(token=secrets.token_urlsafe(32), kind="recover", account_id=admin.id, code_hash="-",
                             expires_at=utcnow() + timedelta(hours=HOURS)))


def _alert(admin, ok):
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()
    if ok:
        send_email(admin.email, "CountWell Platform: security questions answered", tone="security",
                   title="Your security questions were answered",
                   intro="Someone answered the platform administrator's security questions correctly and can now choose a new password.",
                   rows=[("From", ip or "—", False)],
                   paragraphs=["If this wasn't you, reset your password from the platform sign-in page straight away and change the answers in the settings."],
                   note="Signing in still needs the code sent to this email.")
    else:
        send_email(admin.email, "CountWell Platform: wrong security answers", tone="danger",
                   title="Wrong answers to your security questions",
                   intro="Someone tried to recover the platform administrator's password and got at least one answer wrong.",
                   rows=[("From", ip or "—", False)],
                   paragraphs=[f"After {TRIES} wrong tries in {HOURS} hours, the questions are locked for {HOURS} hours."],
                   note="If this wasn't you, nothing was changed. Your password stays the same.")


def _page(step, **kw):
    # q_step: 0 (email), 1-5 (a question), "wrong" or "locked". step=None: no sign-in progress bar on top
    return render_template("platform/recover.html", q_step=step, step=None, total=len(QUESTIONS), questions=QUESTIONS,
                           platform=True, page_title="Security questions", **kw)


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    """Step 0: the administrator's email. Wrong emails go on to the questions too, so nothing is given away."""
    if not recovery_on():
        abort(404)
    if request.method == "POST":
        email = "".join((request.form.get("email") or "").split()).lower()[:255]
        if "@" not in email:
            return _page(0, error="Enter the platform administrator's email.", email=email), 422
        session[KEY] = {"email": email, "answers": [], "started": time.time()}
        return redirect(url_for("platform.recover_step", step=1))
    session.pop(KEY, None)
    return _page(0)


@bp.route("/recover/<int:step>", methods=["GET", "POST"])
def recover_step(step):
    if not recovery_on():
        abort(404)
    st = session.get(KEY)
    if not st or time.time() - st.get("started", 0) > ROUND_MINUTES * 60:
        session.pop(KEY, None)
        return redirect(url_for("platform.recover"))
    expected = len(st["answers"]) + 1
    if step != expected or not 1 <= step <= len(QUESTIONS):
        return redirect(url_for("platform.recover_step", step=min(expected, len(QUESTIONS))))
    setting, question, kind = QUESTIONS[step - 1]
    if request.method == "GET":
        return _page(step, question=question, kind=kind)
    typed = normal(kind, request.form.get("answer"))
    if not typed:
        return _page(step, question=question, kind=kind,
                     error="Choose the date." if kind == "date" else "Write your answer."), 422
    st["answers"].append(_digest(step, typed))
    session[KEY] = st
    if step < len(QUESTIONS):
        return redirect(url_for("platform.recover_step", step=step + 1))

    # the last answer: now everything is checked at once
    session.pop(KEY, None)
    admin = PlatformAdmin.query.filter_by(email=st["email"]).first()
    if admin is not None and _fails(admin) >= TRIES:
        return _page("locked"), 429
    right = admin is not None and all(
        hmac.compare_digest(given, _digest(i, normal(k, current_app.config.get(s))))
        for i, (given, (s, _, k)) in enumerate(zip(st["answers"], QUESTIONS), start=1))
    if not right:
        left = None
        if admin is not None:
            _note_fail(admin)
            db.session.commit()
            _alert(admin, ok=False)
            left = max(0, TRIES - _fails(admin))
        return _page("wrong", left=left if left is not None else TRIES - 1), 422
    _alert(admin, ok=True)
    return redirect(url_for("platform.reset_password", token=make_reset_token("platform-reset", admin)))
