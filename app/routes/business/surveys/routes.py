"""Surveys (/<business>/surveys/): made in steps (pop-ups: title and message, questions, open and share), then
read the answers. Managers and up."""
import json

from flask import flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Role, Survey, SurveyResponse
from app.models.business.survey import COLUMN_KINDS, DEFAULT_UNITS, QUESTION_KINDS
from app.routes.business.surveys import bp
from app.routes.business.surveys import services as svc
from app.routes.business.surveys.services import (MAX_COLUMNS, MAX_QUESTIONS, SurveyError, excel, new_link, num,
                                                  summary)
from app.utils.audit import audit
from app.utils.permissions import require_role
from app.utils.tenant import scoped

ROLE = Role.MANAGER
EXAMPLE = [{"id": "q1", "kind": "list", "label": "Which products did you see, and at what price?", "required": True,
            "columns": [{"id": "c1", "label": "Product", "kind": "text"},
                        {"id": "c2", "label": "Unit", "kind": "unit", "units": DEFAULT_UNITS},
                        {"id": "c3", "label": "Price", "kind": "number"}]}]


def _survey(code):
    """This business's survey by its code (the same random code as its link): /<business>/surveys/h7trv3vwky."""
    return scoped(Survey).filter(Survey.token == (code or "").lower()).first_or_404()


def public_link(survey):
    return url_for("survey_public.fill", token=survey.token, _external=True)


def survey_json(s):
    """What a survey's step pop-ups are filled with."""
    return {"code": s.token, "title": s.title, "intro": s.intro or "", "questions": s.questions or [],
            "draft": bool(s.draft), "steps": svc.steps(s), "link": public_link(s), "answered": bool(s.responses),
            "actions": {k: url_for("surveys.step", code=s.token, step=k) for k, _ in svc.STEPS}}


@bp.route("/")
@require_role(ROLE)
def index(reopen=None, status=200):
    """Every survey: drafts (their steps, Continue), then the others. ?next=<code> opens a draft's next step,
    ?edit=<code>&step=… one step of a survey; reopen: a step whose save didn't pass, with what was typed and why."""
    surveys = scoped(Survey).order_by(Survey.created_at.desc()).all()
    counts = dict(db.session.query(SurveyResponse.survey_id, func.count(SurveyResponse.id))
                  .filter(SurveyResponse.business_id == current_user.business_id)
                  .group_by(SurveyResponse.survey_id).all())
    if reopen is None:
        code = request.args.get("next") or request.args.get("edit")
        s = next((x for x in surveys if x.token == code), None)
        if s is not None:
            nxt = svc.next_step(s) if request.args.get("next") else None
            key = nxt["key"] if nxt else request.args.get("step")
            if key in dict(svc.STEPS):
                reopen = {"step": key, "survey": survey_json(s), "error": ""}
    open_count = sum(1 for s in surveys if s.is_open)
    groups = [  # top to bottom: what still needs writing first
        ("drafts", "Not finished", "Steps still to write: the link takes no answers yet", [s for s in surveys if s.draft]),
        ("open", "Open", "The link takes answers", [s for s in surveys if not s.draft and s.is_open]),
        ("closed", "Closed", "No more answers; open one again from its ⋮ menu", [s for s in surveys if not s.draft and not s.is_open]),
    ]
    return render_template("business/surveys/index.html", page_title="Surveys",
                           page_detail=f"{len(surveys)} surveys · {open_count} open", surveys=surveys, counts=counts, groups=groups,
                           link_of=public_link, survey_json=survey_json, next_step=svc.next_step, reopen=reopen,
                           error=(reopen or {}).get("error") or None,           # (for the desktop app: bridge.py)
                           kinds=QUESTION_KINDS, column_kinds=COLUMN_KINDS, default_units=DEFAULT_UNITS,
                           max_questions=MAX_QUESTIONS, max_columns=MAX_COLUMNS, example=EXAMPLE), status


@bp.route("/new", methods=["POST"])
@require_role(ROLE)
def new():
    """Step 1: title and message. The survey is a draft (its link takes no answers) until step 3."""
    title, intro = request.form.get("title", ""), request.form.get("intro", "")
    try:
        survey = svc.start(current_user, title, intro)
        db.session.flush()
        audit("survey.create", f"Survey {survey.title} (draft)")
        db.session.commit()
    except SurveyError as e:
        db.session.rollback()
        return index({"step": "details", "error": str(e),
                      "survey": {"title": title, "intro": intro, "draft": True,
                                 "actions": {"details": url_for("surveys.new")}}}, 422)
    return redirect(url_for("surveys.index", next=survey.token))


def _posted_questions():
    try:
        return json.loads(request.form.get("questions") or "[]")
    except ValueError:
        return None


@bp.route("/<code>/step/<step>", methods=["POST"])
@require_role(ROLE)
def step(code, step):
    """A draft's next step (step 3 opens it), or a change to a survey's title, message or questions."""
    survey = _survey(code)
    try:
        if step == "details":
            svc.save_details(survey, request.form.get("title", ""), request.form.get("intro", ""))
        elif step == "questions":
            svc.save_questions(survey, _posted_questions())
        elif step == "share" and survey.draft:
            svc.publish(survey)
        else:
            return redirect(url_for("surveys.results", code=survey.token))
        audit("survey.edit" if not survey.draft else "survey.step", f"Survey {survey.title}: {step}")
        db.session.commit()
    except SurveyError as e:
        db.session.rollback()
        s = survey_json(_survey(code))
        if step == "details":
            s.update(title=request.form.get("title", ""), intro=request.form.get("intro", ""))
        if step == "questions" and isinstance(_posted_questions(), list):
            s["questions"] = _posted_questions()
        return index({"step": step, "survey": s, "error": str(e)}, 422)
    if survey.draft:
        return redirect(url_for("surveys.index", next=survey.token))
    if step == "share":
        flash("Survey open. Copy the link and share it.", "success")
    else:
        flash("Survey saved. The link stays the same.", "success")
    return redirect(url_for("surveys.results", code=survey.token))


@bp.route("/<code>")
@require_role(ROLE)
def results(code):
    survey = _survey(code)
    if survey.draft:                                  # a draft has no answers yet: carry on with its steps
        return redirect(url_for("surveys.index", next=survey.token))
    responses = SurveyResponse.query.filter_by(survey_id=survey.id).order_by(SurveyResponse.id).all()
    return render_template(
        "business/surveys/results.html", page_title=survey.title,
        page_detail=f"{len(responses)} answers · {'open' if survey.is_open else 'closed'}", survey=survey,
        responses=responses, summary=summary(survey, responses), link=public_link(survey), num=num,
        recent=list(reversed(responses))[:50],
    )


@bp.route("/<code>/open", methods=["POST"])
@require_role(ROLE)
def toggle(code):
    survey = _survey(code)
    if survey.draft:
        return redirect(url_for("surveys.index", next=survey.token))
    survey.is_open = not survey.is_open
    audit("survey.open" if survey.is_open else "survey.close", f"Survey {survey.title}")
    db.session.commit()
    flash("Survey open: the link takes answers again." if survey.is_open
          else "Survey closed: the link shows that it is closed.", "success")
    return redirect(url_for("surveys.results", code=survey.token))


@bp.route("/<code>/new-link", methods=["POST"])
@require_role(ROLE)
def change_link(code):
    survey = _survey(code)
    try:
        new_link(survey)
    except SurveyError as e:
        flash(str(e), "error")
        return redirect(url_for("surveys.results", code=survey.token))
    audit("survey.new_link", f"Survey {survey.title}")
    db.session.commit()
    flash("New link made. The old one no longer opens this survey (this page has moved to the new code too).", "success")
    return redirect(url_for("surveys.results", code=survey.token))


@bp.route("/<code>/delete", methods=["POST"])
@require_role(ROLE)
def delete(code):
    survey = _survey(code)
    audit("survey.delete", f"Survey {survey.title} ({len(survey.responses)} answers)")
    db.session.delete(survey)
    db.session.commit()
    flash("Survey and its answers deleted.", "success")
    return redirect(url_for("surveys.index"))


@bp.route("/<code>/answers/<int:rid>/delete", methods=["POST"])
@require_role(ROLE)
def delete_response(code, rid):
    survey = _survey(code)
    response = SurveyResponse.query.filter_by(id=rid, survey_id=survey.id).first_or_404()
    db.session.delete(response)
    audit("survey.delete_answer", f"Survey {survey.title}: one answer")
    db.session.commit()
    flash("Answer deleted.", "success")
    return redirect(url_for("surveys.results", code=survey.token) + "#answers")


@bp.route("/<code>/excel")
@require_role(ROLE)
def download(code):
    survey = _survey(code)
    responses = SurveyResponse.query.filter_by(survey_id=survey.id).order_by(SurveyResponse.id).all()
    buf = excel(survey, responses, current_user.business.name)
    safe = "".join(c if c.isalnum() or c in " -_" else " " for c in survey.title).strip() or "survey"
    return send_file(buf, as_attachment=True, download_name=f"{safe[:60]}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

