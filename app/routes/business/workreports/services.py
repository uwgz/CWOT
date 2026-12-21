"""Work reports: who fills which form, saving reports, what administrators see, and 10 PM reminders in each
person's time zone. A report is for today or this week and can change until the period ends."""
from datetime import datetime, timedelta, timezone

from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Business, Role, SchemaMark, User, WorkReport, WorkReportFile, WorkReportForm
from app.models.business.survey import new_token
from app.models.business.work_report import FREQUENCIES, REMIND_HOUR, WEEKDAYS
from app.models.mixins import utcnow
from app.routes.business.notifications.services import notify
from app.routes.business.surveys.services import SurveyError, clean_answers, clean_questions
from app.routes.business.workreports.defaults import DEFAULT_FORMS
from app.utils.tenant import for_business
from app.utils.timezones import local_now
from config import BUSINESS_PREFIX

KINDS = {"text": "Short answer", "long": "Long answer", "number": "Number", "choice": "Pick one", "choices": "Pick one or more"}
MAX_FILES = 5
MAX_BYTES = 3_000_000                 # per file (photos are made smaller on the phone before they are sent)
FILE_TYPES = {"pdf": ("application/pdf", b"%PDF"), "png": ("image/png", b"\x89PNG\r\n\x1a\n"),
              "jpg": ("image/jpeg", b"\xff\xd8\xff"), "jpeg": ("image/jpeg", b"\xff\xd8\xff"), "webp": ("image/webp", b"RIFF")}
ACCEPT = ",".join("." + ext for ext in FILE_TYPES)


class ReportError(ValueError):
    pass


def _code(model):
    for _ in range(20):
        code = new_token()
        if not model.query.filter_by(code=code).first():
            return code
    raise ReportError("Could not make a link. Try again.")


# ------------------------------------------------------------------ the forms

def ensure_defaults(business):
    """Give a business the suggested daily and weekly reports, once (an administrator may delete them later)."""
    mark = f"workreports:{business.id}"
    if db.session.get(SchemaMark, mark) is not None:
        return False
    from app.utils import live

    with live.quietly():                     # (set up by the app, not a change anyone made)
        for f in DEFAULT_FORMS:
            db.session.add(WorkReportForm(business_id=business.id, code=_code(WorkReportForm), title=f["title"],
                                          frequency=f["frequency"], days=list(f["days"]),
                                          questions=[dict(q) for q in f["questions"]], everyone=True))
        db.session.add(SchemaMark(name=mark))
    return True


def fills_reports(user):
    """Everyone fills reports except administrators (and accounts that can't sign in)."""
    return user is not None and user.is_active_account and user.role != Role.ADMIN


def assignees(form):
    """The people who fill this form."""
    if form.everyone:
        people = for_business(User, form.business_id).filter(User.is_active_account.is_(True)).all()
    else:
        people = form.people
    return sorted((u for u in people if fills_reports(u)), key=lambda u: u.full_name.lower())


def forms_for(user):
    """The active forms this person fills."""
    if not fills_reports(user):
        return []
    forms = for_business(WorkReportForm, user.business_id).filter(WorkReportForm.is_active.is_(True)).order_by(WorkReportForm.id).all()
    return [f for f in forms if f.everyone or any(p.id == user.id for p in f.people)]


# A report is made in steps (pop-ups on the Work reports page): 1 the name and the days it is due (it is then a
# draft: nobody fills it), 2 who fills it, 3 the questions; saving the last one turns it on.
STEPS = (("details", "Name and days"), ("who", "Who fills it"), ("questions", "Questions"))


def steps(form):
    """[{key, n, label, done}] (all done once the report is made)."""
    keys = [k for k, _ in STEPS]
    upto = keys.index(form.draft) if form.draft in keys else len(keys)
    return [{"key": k, "n": n, "label": label, "done": n - 1 < upto} for n, (k, label) in enumerate(STEPS, 1)]


def next_step(form):
    return next((s for s in steps(form) if not s["done"]), None)


def clean_details(title, frequency, days):
    title = " ".join((title or "").split())[:120]
    if not title:
        raise ReportError("Give the report a name, e.g. Daily report.")
    if frequency not in FREQUENCIES:
        raise ReportError("Choose daily or weekly.")
    days = sorted({int(d) for d in days if str(d).isdigit() and 0 <= int(d) <= 6})
    if not days:
        raise ReportError("Choose the day it is due." if frequency == "weekly" else "Choose at least one day.")
    return title, frequency, days[:1] if frequency == "weekly" else days


def clean_people(business_id, everyone, people_ids):
    """[] for everyone, or the people chosen (who can fill reports)."""
    if everyone:
        return []
    wanted = {int(i) for i in people_ids if str(i).isdigit()}
    people = [u for u in for_business(User, business_id).filter(User.id.in_(wanted)) if fills_reports(u)]
    if not people:
        raise ReportError("Choose who fills this report.")
    return people


def clean_report_questions(questions):
    try:
        questions = clean_questions(questions)
    except SurveyError as e:
        raise ReportError(str(e)) from e
    if any(q["kind"] not in KINDS for q in questions):
        raise ReportError("Reports take short or long answers, numbers and choices.")
    return questions


def start(user, title, frequency, days):
    """Step 1: a draft (off: nobody fills it or gets reminders), for everyone except administrators."""
    title, frequency, days = clean_details(title, frequency, days)
    form = WorkReportForm(business_id=user.business_id, code=_code(WorkReportForm), created_by_name=user.full_name,
                          title=title, frequency=frequency, days=days, questions=[], everyone=True,
                          is_active=False, draft="who")
    db.session.add(form)
    return form


def save_step(form, step, posted):
    """One step (posted: the pop-up's fields). True when it made the report (the last step of a draft)."""
    if step == "details":
        form.title, form.frequency, form.days = clean_details(posted.get("title"), posted.get("frequency"),
                                                              posted.getlist("days"))
    elif step == "who":
        everyone = posted.get("who") != "chosen"
        form.people, form.everyone = clean_people(form.business_id, everyone, posted.getlist("people")), everyone
    elif step == "questions":
        form.questions = clean_report_questions(json_list(posted.get("questions")))
    else:
        raise ReportError("There is no such step.")
    if form.draft != step:
        return False
    keys = [k for k, _ in STEPS]
    form.draft = keys[keys.index(step) + 1] if step != keys[-1] else None
    if form.draft is None:
        form.is_active = True
        return True
    return False


def json_list(text):
    import json
    try:
        value = json.loads(text or "[]")
    except ValueError:
        return None
    return value


# ------------------------------------------------------------------ one person's report

def current_period(form, user, now=None):
    """(period, the person's local date) for the report they can fill now."""
    today = local_now(user, now).date()
    return form.period(today), today


def report_for(form, user, period):
    return WorkReport.query.filter_by(form_id=form.id, user_id=user.id, period=period).first()


def status(form, user, now=None):
    """What the person's page shows for one form: due now or not, sent or not."""
    period, today = current_period(form, user, now)
    report = report_for(form, user, period)
    if form.frequency == "weekly":
        due = True
        when = WEEKDAYS[form.days[0]] if form.days else ""
    else:
        due = form.is_due_on(today)
        when = "today"
    return {"form": form, "period": period, "report": report, "due": due, "when": when}


def read_file(file):
    """(filename, mime, data) for a photo or PDF, or raises ReportError."""
    name = secure_filename(file.filename or "") or "report"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in FILE_TYPES:
        raise ReportError("Send photos (JPG, PNG, WebP) or PDF files.")
    data = file.read(MAX_BYTES + 1)
    if not data:
        raise ReportError(f"{name} is empty.")
    if len(data) > MAX_BYTES:
        raise ReportError(f"{name} is too big: at most {MAX_BYTES // 1_000_000} MB.")
    mime, start = FILE_TYPES[ext]
    if not data.startswith(start):
        raise ReportError(f"{name} isn't a real .{ext} file.")
    return name[-255:], mime, data


def save_report(form, user, formdata, files, now=None):
    """Save the person's report for the current period (a new one, or changes to it). Returns (report, errors);
    errors = {question id: message} and nothing is saved when there are any. Raises ReportError for file problems."""
    period, _ = current_period(form, user, now)
    report = report_for(form, user, period)
    uploads = [f for f in files if f and f.filename]
    kept = len(report.files) if report else 0
    if kept + len(uploads) > MAX_FILES:
        raise ReportError(f"At most {MAX_FILES} photos or PDFs per report.")
    read = [read_file(f) for f in uploads]
    answers, errors = clean_answers(form, formdata)
    has_files = bool(read) or kept > 0
    if has_files:                       # photos or PDFs can replace typing: questions are then optional
        errors = {k: v for k, v in errors.items() if v != "Please answer this question."}
    if errors:
        return None, errors
    if not answers and not has_files:
        return None, {"_": "Answer the questions, or add a photo or PDF of your report."}
    if report is None:
        report = WorkReport(business_id=form.business_id, form_id=form.id, user_id=user.id, user_name=user.full_name,
                            period=period, code=_code(WorkReport), answers=answers)
        db.session.add(report)
    else:
        report.answers = answers
        report.updated_at = utcnow()
    for name, mime, data in read:
        report.files.append(WorkReportFile(business_id=form.business_id, code=_code(WorkReportFile), filename=name,
                                           mime=mime, size=len(data), data=data))
    db.session.flush()
    return report, {}


def can_change(report, user, now=None):
    """The person can change their own report while its period isn't over."""
    return report.user_id == user.id and current_period(report.form, user, now)[0] == report.period


def can_read(report, user):
    return report.business_id == user.business_id and (user.has_role(Role.ADMIN) or report.user_id == user.id)


# ------------------------------------------------------------------ what administrators see

def overview(business_id, now=None):
    """Per active form: each person, their report for their current period, and how many of the last 7 periods
    they sent (daily: the due days of the last 7 days, today left out; weekly: the last 4 weeks)."""
    out = []
    forms = for_business(WorkReportForm, business_id).filter(WorkReportForm.is_active.is_(True)).order_by(WorkReportForm.id).all()
    for form in forms:
        people = assignees(form)
        sent = {(r.user_id, r.period): r for r in WorkReport.query.filter(WorkReport.form_id == form.id,
                                                                          WorkReport.sent_at >= utcnow() - timedelta(days=40))}
        rows = []
        for u in people:
            today = local_now(u, now).date()
            period = form.period(today)
            if form.frequency == "weekly":
                past = [form.period(today - timedelta(weeks=w)) for w in range(1, 5)]
            else:
                past = [form.period(d) for d in (today - timedelta(days=n) for n in range(1, 8)) if form.is_due_on(d)]
            rows.append({"user": u, "report": sent.get((u.id, period)), "due": form.frequency == "weekly" or form.is_due_on(today),
                         "done": sum(1 for p in past if (u.id, p) in sent), "of": len(past)})
        out.append({"form": form, "rows": rows, "sent": sum(1 for r in rows if r["report"]),
                    "expected": sum(1 for r in rows if r["due"])})
    return out


# ------------------------------------------------------------------ reminders at 10 PM

def fill_link(form):
    return f"{BUSINESS_PREFIX}/work-reports/{form.code}"


def send_reminders(now=None):
    """Remind everyone whose report is due and not sent yet, from 10 PM in their own time zone (an email and a
    notification, once per report). Run every hour (cron) and now and then on page requests. Returns how many."""
    now = now or datetime.now(timezone.utc)
    sent = 0
    for business in Business.query.filter(Business.is_active.is_(True)):
        if ensure_defaults(business):
            db.session.flush()
        forms = for_business(WorkReportForm, business.id).filter(WorkReportForm.is_active.is_(True)).all()
        for form in forms:
            for user in assignees(form):
                local = local_now(user, now)
                if local.hour < REMIND_HOUR or not form.is_due_on(local.date()):
                    continue
                period = form.period(local.date())
                if report_for(form, user, period) is not None:
                    continue
                weekly = form.frequency == "weekly"
                sent += notify(
                    business.id, [user], kind="report", key=f"report:{form.id}:{period}"[:80],
                    title=f"{form.title}: please send it",
                    body=("Your report for this week is due today." if weekly else "Your report for today is due.")
                    + " It takes a few minutes; you can also send a photo or PDF.",
                    link=fill_link(form),
                    email={"subject": f"your {form.title.lower()} is due", "tone": "info",
                           "intro": f"Hi {user.first_name}, it's time to send your {form.title.lower()} for "
                                    f"{business.name}.",
                           "paragraphs": ["Answer the questions, or send a photo or PDF of your report."],
                           "button": ("Fill in the report", fill_link(form))})
    db.session.commit()
    return sent


_last_check = {}


def maybe_send_reminders(app, now=None):
    """On page requests: at most every 10 minutes per server, and only when it is 10 PM or later somewhere
    people are (so most requests do nothing). A cron hitting /altar/cron/reports every hour is the reliable way."""
    now = now or datetime.now(timezone.utc)
    last = _last_check.get(id(app))
    if last is not None and now - last < timedelta(minutes=10):
        return 0
    _last_check[id(app)] = now
    from app.utils.timezones import DEFAULT, zone

    try:
        names = {n for (n,) in db.session.query(Business.timezone).distinct() if n} | {DEFAULT}
        if not any(now.astimezone(zone(n)).hour >= REMIND_HOUR for n in names):
            return 0
        return send_reminders(now)
    except Exception:
        db.session.rollback()
        app.logger.exception("Work report reminders failed")
        return 0
