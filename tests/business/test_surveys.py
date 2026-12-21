"""Surveys: questions shared as a link (/s/<token>) that anyone answers without an account; results for managers."""
import json
from io import BytesIO

from openpyxl import load_workbook

from app.extensions import db
from app.models import Business, Role, Survey, SurveyResponse
from app.models.business.survey import TOKEN_LENGTH, TOKEN_LETTERS
from app.routes.business.surveys.services import SurveyError, clean_questions

URL = "/kigaliretail/surveys/"
PRICES = {"id": "q1", "kind": "list", "label": "Products and prices", "required": True,
          "columns": [{"id": "c1", "label": "Product", "kind": "text"}, {"id": "c2", "label": "Price", "kind": "number"}]}
WHERE = {"id": "q2", "kind": "choice", "label": "Which market?", "required": False, "options": ["Kimironko", "Nyabugogo"]}
NOTE = {"id": "q3", "kind": "long", "label": "Anything else?", "required": False}


def make_survey(client, questions=(PRICES, WHERE, NOTE), title="Market prices"):
    """A survey made in its 3 steps (pop-ups): title and message (a draft), questions, open and share."""
    res = client.post(URL + "new", data={"title": title, "intro": "Thank you!"})
    assert res.status_code == 302, res.get_data(as_text=True)[:500]
    survey = Survey.query.filter_by(title=title).one()
    assert survey.draft and not survey.is_open
    res = client.post(URL + f"{survey.token}/step/questions", data={"questions": json.dumps(list(questions))})
    assert res.status_code == 302, res.get_data(as_text=True)[:500]
    assert client.post(URL + f"{survey.token}/step/share").status_code == 302
    db.session.refresh(survey)
    assert not survey.draft and survey.is_open
    return survey


def answer(client, survey, rows=(), **fields):
    data = {f"q_{k}": v for k, v in fields.items()}
    data["l_q1_c1"] = [r[0] for r in rows]
    data["l_q1_c2"] = [r[1] for r in rows]
    return client.post(f"/s/{survey.token}", data=data)


def test_a_manager_makes_a_survey_with_a_unique_link(client, make_user, sign_in):
    make_user()
    sign_in()
    s1, s2 = make_survey(client), make_survey(client, title="Second")
    assert len(s1.token) == TOKEN_LENGTH and set(s1.token) <= set(TOKEN_LETTERS) and s1.token != s2.token
    res = client.post(URL + "new", data={"title": "Third", "intro": "Thanks!"})
    third = Survey.query.filter_by(title="Third").one()
    assert res.headers["Location"].endswith(f"/kigaliretail/surveys/?next={third.token}")      # step 2 next
    page = client.get(URL + f"?next={third.token}").get_data(as_text=True)
    assert "Draft" in page and '"step": "questions"' in page                                    # it opens by itself
    assert b"not open yet" in client.get(f"/s/{third.token}").data                       # its link takes no answers
    assert client.post(URL + f"{third.token}/step/share").status_code == 422                 # questions first
    assert client.get(URL + third.token).headers["Location"].endswith(f"?next={third.token}")   # no results yet
    page = client.get(URL + s1.token).get_data(as_text=True)
    assert f"/s/{s1.token}" in page and "No answers yet" in page
    assert "Surveys" in client.get(URL).get_data(as_text=True)


def test_people_answer_without_an_account_and_keep_adding_rows(app, client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    client.post("/firm/logout")
    page = client.get(f"/s/{survey.token}")
    assert page.status_code == 200 and b"Market prices" in page.data and b"Add another" in page.data
    rows = [(f"Product {n}", str(1000 + n)) for n in range(60)] + [("", "")]          # empty rows are skipped
    res = answer(client, survey, rows, q2="Kimironko")
    assert res.status_code == 302 and res.headers["Location"].endswith(f"/s/{survey.token}/thanks")
    assert b"Thank you" in client.get(res.headers["Location"]).data
    saved = SurveyResponse.query.one()
    assert saved.business_id == survey.business_id and len(saved.answers["q1"]) == 60
    assert saved.answers["q1"][0] == ["Product 0", 1000.0] and saved.answers["q2"] == "Kimironko"


def test_answers_are_checked_and_nothing_typed_is_lost(client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    res = answer(client, survey, [])                                                  # the list is required
    assert res.status_code == 422 and b"Add at least one row" in res.data
    res = answer(client, survey, [("Cement", "eleven")])
    assert res.status_code == 422 and b"must be a number" in res.data and b'value="Cement"' in res.data
    res = answer(client, survey, [("Cement", "11,500")], q2="Not an option")         # a made-up choice is ignored
    assert res.status_code == 302 and SurveyResponse.query.one().answers == {"q1": [["Cement", 11500.0]]}
    assert client.post(f"/s/{survey.token}", data={"l_q1_c1": "x", "website": "spam"}).status_code == 302
    assert SurveyResponse.query.count() == 1                                          # the robot's answer: dropped


def test_the_results_add_the_rows_up(client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    answer(client, survey, [("Cement 50kg", "11500"), ("Nails", "2000")], q2="Kimironko")
    answer(client, survey, [("cement  50KG", "12500"), ("Iron sheet", "9000")], q2="Nyabugogo", q3="Prices went up")
    page = client.get(URL + survey.token).get_data(as_text=True)
    assert "Cement 50kg" in page and "12,000" in page and "Prices went up" in page    # 11,500 and 12,500 -> 12,000
    res = client.get(URL + f"{survey.token}/excel")
    wb = load_workbook(BytesIO(res.data))
    assert wb.sheetnames == ["Answers", "Products and prices", "Products and prices summary"]
    assert wb["Products and prices"].max_row == 5                                      # header + 4 rows
    summary = list(wb["Products and prices summary"].values)
    assert summary[1][:2] == ("Cement 50kg", 2) and summary[1][2:] == (11500, 12000, 12500)


def test_closing_editing_and_a_new_link(client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    answer(client, survey, [("Rice", "1500")])
    client.post(URL + f"{survey.token}/open")
    assert not db.session.get(Survey, survey.id).is_open
    assert b"This survey is closed" in client.get(f"/s/{survey.token}").data
    assert answer(client, survey, [("Rice", "1600")]).status_code == 410 and SurveyResponse.query.count() == 1
    client.post(URL + f"{survey.token}/open")
    old = survey.token
    client.post(URL + f"{survey.token}/new-link")
    new = db.session.get(Survey, survey.id).token
    assert new != old and client.get(f"/s/{old}").status_code == 404 and client.get(f"/s/{new}").status_code == 200
    assert client.get(URL + old).status_code == 404 and client.get(URL + new).status_code == 200   # pages moved too
    edited = dict(PRICES, label="What did you see?")
    res = client.post(URL + f"{new}/step/details", data={"title": "Prices", "intro": ""})
    assert res.status_code == 422                                                   # the message is required
    client.post(URL + f"{new}/step/details", data={"title": "Prices", "intro": "Thanks!"})
    res = client.post(URL + f"{new}/step/questions", data={"questions": json.dumps([edited])})
    assert res.headers["Location"].endswith(URL + new)                              # an open survey: back to it
    survey = db.session.get(Survey, survey.id)
    assert survey.title == "Prices" and survey.questions[0]["label"] == "What did you see?" and survey.token == new
    assert b"Rice" in client.get(URL + survey.token).data                          # answers stay with their question


def test_a_switched_off_business_takes_no_answers(client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    Business.query.one().is_active = False
    db.session.commit()
    assert b"This survey is closed" in client.get(f"/s/{survey.token}").data


def test_other_businesses_and_staff_cannot_see_it(client, make_user, sign_in):
    make_user()
    make_user(username="sam", role=Role.STAFF)
    make_user(business="Huye Shop", username="eric")
    sign_in()
    survey = make_survey(client)
    client.post("/firm/logout")
    sign_in(business="Huye Shop", username="eric")
    assert client.get(f"/huyeshop/surveys/{survey.token}").status_code == 404           # not theirs
    client.post("/firm/logout")
    sign_in(username="sam")
    assert client.get(URL).status_code in (302, 403)
    assert client.get(f"/s/{survey.token}").status_code == 200                       # the link itself is for anyone


def test_deleting(client, make_user, sign_in):
    make_user()
    sign_in()
    survey = make_survey(client)
    answer(client, survey, [("Rice", "1500")])
    answer(client, survey, [("Beans", "900")])
    first = SurveyResponse.query.order_by(SurveyResponse.id).first()
    client.post(URL + f"{survey.token}/answers/{first.id}/delete")
    assert SurveyResponse.query.count() == 1
    client.post(URL + f"{survey.token}/delete")
    assert Survey.query.count() == 0 and SurveyResponse.query.count() == 0
    assert client.get(f"/s/{survey.token}").status_code == 404


def test_questions_are_checked():
    for bad, message in [([], "at least one question"), ([{"kind": "text", "label": ""}], "write the question"),
                         ([{"kind": "choice", "label": "Where?", "options": ["Only one"]}], "two choices"),
                         ([{"kind": "list", "label": "Items", "columns": []}], "at least one box")]:
        try:
            clean_questions(bad)
        except SurveyError as e:
            assert message in str(e), (bad, str(e))
        else:
            raise AssertionError(bad)
    same = clean_questions([{"id": "q1", "kind": "text", "label": "A"}, {"id": "q1", "kind": "text", "label": "B"}])
    assert len({q["id"] for q in same}) == 2                                          # ids stay unique


def test_prices_are_grouped_by_product_and_unit(client, make_user, sign_in):
    make_user()
    sign_in()
    q = {"id": "q1", "kind": "list", "label": "Prices", "required": True,
         "columns": [{"id": "c1", "label": "Product", "kind": "text"}, {"id": "c2", "label": "Unit", "kind": "unit"},
                     {"id": "c3", "label": "Price", "kind": "number"}]}
    survey = make_survey(client, [q])
    assert "kg" in survey.questions[0]["columns"][1]["units"]                         # suggestions given by default
    for rows in ([("Rice", "kg", "1500"), ("Rice", "sack", "70000")],
                 [("rice", "Kgs", "1700"), ("Eggs", "doz", "2400")],
                 [("Eggs", "Dozen", "2600")]):
        res = client.post(f"/s/{survey.token}", data={"l_q1_c1": [r[0] for r in rows], "l_q1_c2": [r[1] for r in rows],
                                                      "l_q1_c3": [r[2] for r in rows]})
        assert res.status_code == 302
    page = client.get(URL + survey.token).get_data(as_text=True)
    assert "1,600" in page and "70,000" in page and "2,500" in page        # rice/kg 1,500–1,700 apart from the sack
    res = client.get(URL + f"{survey.token}/excel")
    summary = list(load_workbook(BytesIO(res.data))["Prices summary"].values)
    assert summary[0][:3] == ("Product", "Unit", "Times named")
    assert {r[:3] for r in summary[1:]} == {("Rice", "kg", 2), ("Eggs", "dozen", 2), ("Rice", "sack", 1)}
