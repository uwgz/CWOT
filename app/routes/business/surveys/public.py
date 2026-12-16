"""The survey link /s/<token>: no sign-in, made for phones. No CSRF check (no account to protect, and a long form
must not expire); a hidden "website" box catches robots."""
from flask import abort, redirect, render_template, request, url_for

from app.extensions import csrf, db
from app.models import Survey
from app.routes.business.media import logo_url
from app.routes.business.surveys import public_bp as bp
from app.routes.business.surveys.services import (MAX_ROWS, SurveyError, clean_answers, save_response)


def _survey_or_404(token):
    survey = Survey.query.filter_by(token=(token or "").lower()).first()
    if survey is None:
        abort(404)
    return survey


def _page(survey, values=None, errors=None, status=200, notice=None):
    values = values if values is not None else {}
    rows = {}
    for q in survey.questions or []:
        if q["kind"] == "list":
            cells = [values.getlist(f"l_{q['id']}_{c['id']}") if hasattr(values, "getlist") else []
                     for c in q["columns"]]
            count = max([len(c) for c in cells] + [0])
            typed = [[(cells[j][i] if i < len(cells[j]) else "") for j in range(len(cells))] for i in range(count)]
            rows[q["id"]] = [r for r in typed if any(x.strip() for x in r)] or [["" for _ in q["columns"]]]
    picked = {q["id"]: values.getlist(f"q_{q['id']}") if hasattr(values, "getlist") else []
              for q in survey.questions or [] if q["kind"] == "choices"}
    return render_template("business/surveys/fill.html", survey=survey, business=survey.business, values=values,
                           errors=errors or {}, rows=rows, picked=picked, logo=logo_url(survey.business),
                           max_rows=MAX_ROWS, notice=notice), status


@bp.route("/<token>", methods=["GET", "POST"])
@csrf.exempt
def fill(token):
    survey = _survey_or_404(token)
    if not survey.accepting:
        return render_template("business/surveys/closed.html", survey=survey, business=survey.business,
                               logo=logo_url(survey.business)), 410 if request.method == "POST" else 200
    if request.method == "GET":
        return _page(survey)
    if request.form.get("website"):                   # filled in by a robot, never by a person (it is hidden)
        return redirect(url_for(".thanks", token=survey.token))
    answers, errors = clean_answers(survey, request.form)
    if errors:
        return _page(survey, request.form, errors, 422)
    if not answers:
        return _page(survey, request.form, status=422, notice="Answer at least one question before sending.")
    try:
        save_response(survey, answers)
        db.session.commit()
    except SurveyError as e:
        db.session.rollback()
        return _page(survey, request.form, status=422, notice=str(e))
    return redirect(url_for(".thanks", token=survey.token))


@bp.route("/<token>/thanks")
def thanks(token):
    survey = _survey_or_404(token)
    return render_template("business/surveys/thanks.html", survey=survey, business=survey.business,
                           logo=logo_url(survey.business))
