"""The desktop app's Surveys (and Audits), Settings and the clock-in reminder."""
from tests.conftest import general
import json
from datetime import date

from flask import g

from app.extensions import db
from app.models import Business, BusinessAudit, OwnerLink, Product, Role, Survey, SurveyResponse
from tests.conftest import PASSWORD as BIZ_PASSWORD
from tests.test_api import API, api_sign_in, auth, get
from tests.test_api_pages import post
from tests.test_owners import PASSWORD as PERSON_PASSWORD, Browser, person, take_confirm_code  # noqa: F401 (fixture)

QUESTIONS = [{"id": "q1", "kind": "choice", "label": "Which market?", "required": True, "options": ["Kimironko", "Nyabugogo"]},
             {"id": "q2", "kind": "number", "label": "Customers at noon", "required": False},
             {"id": "q3", "kind": "list", "label": "Prices you saw", "required": False,
              "columns": [{"id": "c1", "label": "Product", "kind": "text"}, {"id": "c2", "label": "Price", "kind": "number"}]}]


def keep_post(client, path, token, body, keep):
    g.pop("_login_user", None)
    headers = auth(token)
    if keep:
        headers["X-CW-Keep"] = keep
    return client.post(API + path, headers=headers, json=body)


def test_make_a_survey_read_the_answers_and_change_its_link(client, make_user):
    make_user()
    token = api_sign_in(client)
    builder = get(client, "/surveys/builder", token).get_json()
    assert builder["questions"] and builder["max_questions"] == 40 and {k["key"] for k in builder["kinds"]} >= {"text", "list"}

    res = post(client, "/web/surveys/new", token, {"title": "", "intro": ""})
    assert res.status_code == 422 and res.get_json()["errors"]["error"]
    body = post(client, "/web/surveys/new", token, {"title": "Market prices", "intro": "This week"}).get_json()
    assert body["ok"], body
    survey = Survey.query.one()
    assert body["location"].endswith(f"?next={survey.token}")                        # a draft: step 2 next
    draft = get(client, "/surveys", token).get_json()["surveys"][0]
    assert draft["draft"] and [s["key"] for s in draft["steps"] if not s["done"]] == ["questions", "share"]
    assert post(client, f"/web/surveys/{survey.token}/step/questions", token, {"questions": json.dumps(QUESTIONS)}).get_json()["ok"]
    assert post(client, f"/web/surveys/{survey.token}/step/share", token, {}).get_json()["ok"]

    for i, market in enumerate(["Kimironko", "Kimironko", "Nyabugogo"]):
        db.session.add(SurveyResponse(business_id=survey.business_id, survey_id=survey.id,
                                      answers={"q1": market, "q2": 5 + i, "q3": [["Rice", 1400 + i * 100]]}))
    db.session.commit()

    page = get(client, "/surveys", token).get_json()
    assert page["audits"] is True and page["surveys"][0]["answers"] == 3 and page["surveys"][0]["open"]
    one = get(client, f"/surveys/{survey.token}", token).get_json()
    assert one["answers"] == 3 and len(one["recent"]) == 3
    pick = next(s for s in one["summary"] if s["id"] == "q1")
    assert pick["options"][0]["label"] == "Kimironko" and pick["options"][0]["count"] == 2
    number = next(s for s in one["summary"] if s["id"] == "q2")
    assert number["stats"]["min"] == 5 and number["stats"]["max"] == 7
    rows = next(s for s in one["summary"] if s["id"] == "q3")
    assert rows["rows"] == 3

    assert get(client, f"/web/surveys/{survey.token}/excel", token).data[:2] == b"PK"
    assert post(client, f"/web/surveys/{survey.token}/open", token, {}).get_json()["ok"]
    assert db.session.get(Survey, survey.id).is_open is False
    answer = SurveyResponse.query.first()
    assert post(client, f"/web/surveys/{survey.token}/answers/{answer.id}/delete", token, {}).get_json()["ok"]
    assert SurveyResponse.query.count() == 2

    old = survey.token
    res = post(client, f"/web/surveys/{old}/new-link", token, {}).get_json()
    new = db.session.get(Survey, survey.id).token
    assert res["ok"] and new != old and new in res["location"]
    assert get(client, f"/surveys/{old}", token).status_code == 404
    assert post(client, f"/web/surveys/{new}/delete", token, {}).get_json()["ok"]
    assert Survey.query.count() == 0


def test_managers_get_surveys_but_not_audits_and_staff_get_neither(client, make_user):
    make_user()
    make_user(username="mia.m", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    make_user(username="aline.u", role=Role.STAFF, name="Aline Uwase", email="aline@example.com")
    manager = api_sign_in(client, username="mia.m")
    assert get(client, "/surveys", manager).get_json()["audits"] is False
    assert get(client, "/audits", manager).status_code == 403
    staff = api_sign_in(client, username="aline.u")
    assert get(client, "/surveys", staff).status_code == 403
    assert get(client, "/settings", staff).status_code == 403
    assert post(client, "/web/surveys/new", staff, {"title": "x", "questions": "[]"}).status_code == 403


def test_an_audit_from_the_app(client, make_user):
    make_user()
    make_user(username="jean.h", role=Role.AUDITOR, name="Jean Habimana")
    token = api_sign_in(client)
    g.pop("_login_user", None)
    res = post(client, "/web/stock/buy", token, {"mode": "new", "product_type": general(), "product_id": "", "name": "Oil filter", "quantity": "20",
                                                  "unit_cost": "11500", "purchased_on": date.today().isoformat(),
                                                  "notes": "Paid cash"})
    assert res.get_json()["ok"], res.get_json()
    assert Product.query.filter_by(name="Oil filter").count() == 1
    new = get(client, "/audits/new", token).get_json()
    assert {s["key"] for s in new["sections"]} >= {"stock", "cash", "checklist"} and new["locations"] and new["checklist"]

    res = post(client, "/web/surveys/audits/new", token, {"title": "", "note": "", "assigned": "later"})
    assert res.status_code == 422 and res.get_json()["errors"]["error"]
    res = post(client, "/web/surveys/audits/new", token, {"title": "Garage audit", "note": "Start with the store",
                                                          "assigned": new["auditors"][0]["id"]}).get_json()
    assert res["ok"], res
    audit = BusinessAudit.query.one()
    assert res["location"].endswith(f"?next={audit.token}")                        # a draft: step 2 next
    draft = get(client, "/audits", token).get_json()["audits"][0]
    assert draft["status"] == "draft" and [s["key"] for s in draft["draft"]["steps"] if not s["done"]][0] == "check"
    for step, fields in (("check", {"sections": ["stock", "checklist"]}),
                         ("stock", {"locations": [loc["id"] for loc in new["locations"]], "blind": "1"}),
                         ("questions", {"checklist": "Receipts given?"})):
        assert post(client, f"/web/surveys/audits/{audit.token}/step/{step}", token, fields).get_json()["ok"]

    listing = get(client, "/audits", token).get_json()["audits"]
    assert listing[0]["code"] == audit.token and listing[0]["status"] == "open" and listing[0]["total"] >= 2
    one = get(client, f"/audits/{audit.token}", token).get_json()
    assert "job_code" not in one and not one["picked"] and one["results"]["stock"]["rows"][0]["name"] == "Oil filter"
    assert one["results"]["checklist"]["rows"][0]["text"] == "Receipts given?" and one["photos"] == []
    assert get(client, f"/web/surveys/audits/{audit.token}/sheet.pdf", token).data[:4] == b"%PDF"
    assert get(client, f"/web/surveys/audits/{audit.token}/report.xlsx", token).data[:2] == b"PK"

    assert post(client, f"/web/surveys/audits/{audit.token}/open", token, {}).get_json()["ok"]
    assert db.session.get(BusinessAudit, audit.id).status == "closed"
    assert post(client, f"/web/surveys/audits/{audit.token}/new-link", token, {}).status_code == 404   # no links any more
    assert post(client, f"/web/surveys/audits/{audit.token}/delete", token, {}).get_json()["ok"]
    assert BusinessAudit.query.count() == 0


def test_settings_in_the_app(client, make_user):
    make_user()
    token = api_sign_in(client)
    page = get(client, "/settings", token).get_json()
    assert page["admin"] and page["name"] == "Kigali Retail" and page["share"]["max"] == 160
    assert page["owners"] == [] and page["zones"] and page["currency"]["code"]

    assert post(client, "/web/settings/details", token, {"contact_phone": "+250 788 000 000", "contact_email": "info@example.com",
                                                          "contact_address": "KN 4 Ave", "tax_id": ""}).get_json()["ok"]
    res = post(client, "/web/settings/details", token, {"contact_email": "not an email"})
    assert res.status_code == 422 and "contact_email" in res.get_json()["errors"]
    assert post(client, "/web/settings/share", token, {"share_text": "Spare parts in Kigali."}).get_json()["ok"]
    assert post(client, "/web/settings/share", token, {"share_text": "x" * 200}).get_json()["ok"] is False
    assert post(client, "/web/settings/colors", token, {"bar": "#14213D", "primary": "", "second": "", "third": ""}).get_json()["ok"]
    assert post(client, "/web/settings/colors", token, {"bar": "#FFFFFF", "primary": "", "second": "", "third": ""}).get_json()["ok"] is False
    assert post(client, "/web/settings/colors", token, {"reset": "1"}).get_json()["ok"]
    assert post(client, "/web/settings/timezone", token, {"timezone": "Africa/Nairobi"}).get_json()["ok"]
    assert post(client, "/web/settings/clock-in", token, {"required": "1"}).get_json()["ok"]

    business = Business.query.filter_by(username="kigaliretail").one()
    assert business.contact_phone == "+250 788 000 000" and business.share_text == "Spare parts in Kigali."
    assert business.bar_color is None and business.timezone == "Africa/Nairobi" and business.clock_in_required

    me = get(client, "/me", token).get_json()
    assert me["clock"]["required"] is True and me["clock"]["in_today"] is False and me["clock"]["today"]
    assert post(client, "/punch", token, {"action": "in"}).status_code == 200
    assert get(client, "/me", token).get_json()["clock"]["in_today"] is True


def test_approve_an_owner_from_the_app_in_two_steps(app, client, make_user, person):  # noqa: F811
    boss = make_user()
    me = Browser(app.test_client())
    me.post("/private/login", data={"email": person.email, "password": PERSON_PASSWORD})
    from tests.conftest import enter_code
    g.pop("_login_user", None)
    assert enter_code(me.client, "/private").status_code == 302
    handle = person.username
    me.post(f"/{handle}/accounts/businesses/link", data={"biz_handle": "kigaliretail", "secret_check": PERSON_PASSWORD})
    assert me.post(f"/{handle}/accounts/businesses/code", data={"code": take_confirm_code()}).status_code == 302
    link = OwnerLink.query.one()

    from app.models import Employee

    db.session.add(Employee(business_id=boss.business_id, first_name="Jean", last_name="Habimana", job_title="Partner", salary=0))
    db.session.commit()
    token = api_sign_in(client)
    page = get(client, "/settings", token).get_json()
    assert page["owners"][0]["code"] == link.code and page["owners"][0]["status"] == "asked"
    member = str(page["owner_link_team"][0]["id"])

    res = post(client, f"/web/settings/owners/{link.code}/approve", token, {"employee": member, "secret_check": "wrong"}).get_json()
    assert res["ok"] is False
    res = post(client, f"/web/settings/owners/{link.code}/approve", token, {"employee": member, "secret_check": BIZ_PASSWORD}).get_json()
    assert res["ok"] and res["location"].endswith("owners/code") and res["keep"]
    keep = res["keep"]
    code = take_confirm_code()

    # Without what the app keeps between the two steps, the code page has nothing to approve
    lost = keep_post(client, "/web/settings/owners/code", token, {"code": code}, None).get_json()
    assert lost["ok"] is False
    wrong = keep_post(client, "/web/settings/owners/code", token, {"code": "000000" if code != "000000" else "111111"}, keep)
    assert wrong.status_code == 422 and wrong.get_json()["errors"]["error"]
    keep = wrong.get_json().get("keep") or keep
    done = keep_post(client, "/web/settings/owners/code", token, {"code": code}, keep).get_json()
    assert done["ok"], done
    assert db.session.get(OwnerLink, link.id).status == "active"
    assert get(client, "/settings", token).get_json()["owners"][0]["status"] == "active"
