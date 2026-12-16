"""Surveys (/<business>/surveys/): write the questions, share the link, read the answers. Managers and up."""
import json

from flask import flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user
from sqlalchemy import func

from app.extensions import db
from app.models import Role, Survey, SurveyResponse
from app.models.business.survey import COLUMN_KINDS, DEFAULT_UNITS, QUESTION_KINDS
from app.routes.business.surveys import bp
from app.routes.business.surveys.services import (MAX_COLUMNS, MAX_QUESTIONS, SurveyError, create, excel, new_link, num,
                                                  summary, update)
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


@bp.route("/")
@require_role(ROLE)
def index():
    surveys = scoped(Survey).order_by(Survey.created_at.desc()).all()
    counts = dict(db.session.query(SurveyResponse.survey_id, func.count(SurveyResponse.id))
                  .filter(SurveyResponse.business_id == current_user.business_id)
                  .group_by(SurveyResponse.survey_id).all())
    open_count = sum(1 for s in surveys if s.is_open)
    return render_template("business/surveys/index.html", page_title="Surveys",
                           page_detail=f"{len(surveys)} surveys · {open_count} open", surveys=surveys, counts=counts,
                           link_of=public_link)


def _builder(survey=None, title="", intro="", questions=None, error=None, status=200):
    editing = survey is not None
    return render_template(
        "business/surveys/edit.html", page_title="Edit survey" if editing else "New survey",
        page_detail=survey.title if editing else "Write the questions, then share the link", survey=survey,
        title=title, intro=intro, questions=questions if questions is not None else EXAMPLE, error=error,
        kinds=QUESTION_KINDS, column_kinds=COLUMN_KINDS, default_units=DEFAULT_UNITS, max_questions=MAX_QUESTIONS, max_columns=MAX_COLUMNS,
        answered=bool(survey and survey.responses),
    ), status


def _posted_questions():
    try:
        return json.loads(request.form.get("questions") or "[]")
    except ValueError:
        return None


@bp.route("/new", methods=["GET", "POST"])
@require_role(ROLE)
def new():
    if request.method == "GET":
        return _builder()
    title, intro, questions = request.form.get("title", ""), request.form.get("intro", ""), _posted_questions()
    try:
        survey = create(current_user, title, intro, questions)
        db.session.flush()
        audit("survey.create", f"Survey {survey.title}")
        db.session.commit()
    except SurveyError as e:
        db.session.rollback()
        return _builder(title=title, intro=intro, questions=questions if isinstance(questions, list) else [],
                        error=str(e), status=422)
    flash("Survey ready. Copy the link and share it.", "success")
    return redirect(url_for("surveys.results", code=survey.token))


@bp.route("/<code>/edit", methods=["GET", "POST"])
@require_role(ROLE)
def edit(code):
    survey = _survey(code)
    if request.method == "GET":
        return _builder(survey, survey.title, survey.intro or "", survey.questions)
    title, intro, questions = request.form.get("title", ""), request.form.get("intro", ""), _posted_questions()
    try:
        update(survey, title, intro, questions)
        audit("survey.edit", f"Survey {survey.title}")
        db.session.commit()
    except SurveyError as e:
        db.session.rollback()
        return _builder(survey, title, intro, questions if isinstance(questions, list) else [], str(e), 422)
    flash("Survey saved. The link stays the same.", "success")
    return redirect(url_for("surveys.results", code=survey.token))


@bp.route("/<code>")
@require_role(ROLE)
def results(code):
    survey = _survey(code)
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

