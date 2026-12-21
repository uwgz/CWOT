"""Audits (Surveys → Audits): an administrator makes an audit job (for one auditor or any); auditors sign in, see only
Audit jobs, pick one (theirs until they send it), count and sign; the owner sees the differences, downloads the report
and can correct stock."""
from tests.conftest import general
import base64
from datetime import date
from io import BytesIO

from flask import g
from openpyxl import load_workbook
from PIL import Image, ImageDraw

from app.extensions import db
from app.models import BusinessAudit, BusinessAuditPhoto, Notification, Product, Role, StockMovement
from app.routes.business.finance.profit import profit_summary

URL = "/kigaliretail/surveys/audits/"
AJAX = {"X-Audit": "1"}


def buy(client, name="Oil filter", quantity="20", cost="11500"):
    client.post("/kigaliretail/stock/buy", data={"mode": "new", "product_type": general(), "product_id": "", "name": name, "quantity": quantity,
                                                  "unit_cost": cost, "purchased_on": date.today().isoformat(),
                                                  "notes": "Paid cash"})                     # a note is required
    return Product.query.filter_by(name=name).one()


def make_audit(client, **extra):
    """A job made in its steps (pop-ups on the Audits page): 1 details (a draft), 2 what to check, 3 the stock
    count, 4 the questions; the last step needed makes it."""
    import re
    data = {"title": "Garage audit", "note": "Start with the store", "sections": ["stock", "cash", "checklist"],
            "blind": "1", "checklist": "Receipts given?\nCash banked daily?"}
    page = client.get(URL).get_data(as_text=True)
    data["locations"] = re.findall(r'name="locations" value="(\d+)"', page)
    data["assigned"] = (re.findall(r'<option value="(\d+)">Jean Habimana', page) or [""])[0]   # Jean, by default
    data.update(extra)
    res = client.post(URL + "new", data={k: data[k] for k in ("title", "note", "assigned")})
    assert res.status_code == 302 and "next=" in res.headers["Location"], res.get_data(as_text=True)[:400]
    a = BusinessAudit.query.order_by(BusinessAudit.id.desc()).first()
    assert a.status == "draft"
    steps = [("check", {"sections": data["sections"]}),
             ("stock", {"locations": data["locations"], "blind": data["blind"]}),
             ("questions", {"checklist": data["checklist"]})]
    for step, fields in steps:
        if step == "stock" and "stock" not in data["sections"] or step == "questions" and "checklist" not in data["sections"]:
            continue
        res = client.post(URL + f"{a.token}/step/{step}", data=fields)
        assert res.status_code == 302, res.get_data(as_text=True)[:400]
    db.session.refresh(a)
    assert a.status == "open"
    return a


class As:
    """A separate browser for another person (each request with its own signed-in user)."""

    def __init__(self, client):
        self.client = client

    def _call(self, method, *args, **kwargs):
        g.pop("_login_user", None)
        try:
            return getattr(self.client, method)(*args, **kwargs)
        finally:
            g.pop("_login_user", None)

    def get(self, *args, **kwargs):
        return self._call("get", *args, **kwargs)

    def post(self, *args, **kwargs):
        return self._call("post", *args, **kwargs)


def login(app, username):
    from tests.conftest import PASSWORD, take_code

    person = As(app.test_client())
    person.post("/firm/login", data={"business": "kigaliretail"})
    person.post("/kigaliretail/login/", data={"username": username, "password": PASSWORD})
    person.post("/kigaliretail/login/code/", data={"code": take_code()})
    return person


def auditors(make_user):
    make_user(username="jean.h", role=Role.AUDITOR, name="Jean Habimana")
    make_user(username="diane.m", role=Role.AUDITOR, name="Diane Mukamana")


def name(user_id):
    from app.models import User

    return db.session.get(User, user_id).username


def job(a):
    return f"/kigaliretail/audit-jobs/{a.token}"


def signature():
    im = Image.new("RGBA", (400, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).line([(10, 100), (90, 20), (170, 100), (260, 30), (380, 90)], fill=(0, 0, 0, 255), width=5)
    out = BytesIO()
    im.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def test_an_administrator_makes_an_audit_and_managers_cannot(app, client, make_user, sign_in):
    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    auditors(make_user)
    sign_in()
    buy(client)
    a = make_audit(client)
    assert a.blind and a.sections == ["stock", "cash", "checklist"] and len(a.token) == 10
    line = a.expected["stock"][0]
    assert line["name"] == "Oil filter" and line["quantity"] == 20 and line["cost"] == 11500
    assert [q["text"] for q in a.expected["checklist"]] == ["Receipts given?", "Cash banked daily?"]
    page = client.get(URL + a.token).get_data(as_text=True)
    assert "Not picked yet" in page and "/a/" not in page and ">" + a.token + "<" not in page   # the code: only in the address
    assert client.get(f"/a/{a.token}").status_code == 404                                  # no link any more
    assert "Audits" in client.get("/kigaliretail/surveys/").get_data(as_text=True)          # the tab
    client.post("/firm/logout")
    sign_in(username="aline.u")
    assert client.get(URL).status_code == 403 and client.get(URL + a.token).status_code == 403
    assert "Audits" not in client.get("/kigaliretail/surveys/").get_data(as_text=True)      # no tab for managers


def test_the_audit_needs_instructions(app, client, make_user, sign_in):
    make_user()
    sign_in()
    buy(client)
    res = client.post(URL + "new", data={"title": "Garage audit", "note": "  ", "assigned": "later"})
    assert res.status_code == 422 and "instructions" in res.get_data(as_text=True)
    assert BusinessAudit.query.count() == 0


def test_an_audit_is_made_in_steps(app, client, make_user, sign_in):
    make_user()
    sign_in()
    buy(client)
    res = client.post(URL + "new", data={"title": "Cash check", "note": "Count the till", "assigned": "later"})
    a = BusinessAudit.query.one()
    assert res.headers["Location"].endswith(f"?next={a.token}") and a.status == "draft"
    page = client.get(URL + f"?next={a.token}").get_data(as_text=True)
    assert "Draft" in page and "Step 2 of 4" in page and '"step": "check"' in page            # step 2 opens by itself
    assert client.get(URL + a.token).headers["Location"].endswith(f"?next={a.token}")        # no page for a draft
    res = client.post(URL + f"{a.token}/step/check", data={})
    assert res.status_code == 422 and "at least one part" in res.get_data(as_text=True)
    res = client.post(URL + f"{a.token}/step/check", data={"sections": ["cash"]})           # cash only: the last step
    db.session.refresh(a)
    assert res.headers["Location"].endswith(URL) and a.status == "open" and "cash" in a.expected
    assert client.post(URL + f"{a.token}/step/details", data={"title": "x", "note": "y"}).status_code == 422


def test_the_auditor_is_told_and_sees_only_audit_jobs(app, client, make_user, sign_in):
    make_user()
    auditors(make_user)
    sign_in()
    buy(client)
    a = make_audit(client)                                                        # for Jean
    assert {name(n.user_id) for n in Notification.query.filter_by(kind="audit")} == {"jean.h"}
    jean = login(app, "jean.h")
    home = jean.get("/")
    assert home.status_code == 302 and home.headers["Location"].endswith("/kigaliretail/audit-jobs/")
    page = jean.get("/kigaliretail/audit-jobs/").get_data(as_text=True)
    assert "Pick this job" in page and "Garage audit" in page
    assert "/kigaliretail/sales/" not in page and "/kigaliretail/dashboard/" not in page   # one page in the sidebar
    assert jean.get("/kigaliretail/notifications/").status_code == 200           # and the bell
    # every other page of the business is closed to an auditor
    opened = []
    for rule in app.url_map.iter_rules():
        if (not rule.rule.startswith("/<biz:biz>/") or "GET" not in rule.methods or set(rule.arguments) - {"biz"}
                or rule.endpoint.split(".")[0] in ("audit_jobs", "notifications", "auth", "branches", "media")):
            continue
        res = jean.get(rule.rule.replace("<biz:biz>", "kigaliretail"))
        if res.status_code == 200:
            opened.append(rule.rule)
    assert opened == []
    assert jean.get(URL).status_code == 403 and jean.get(URL + a.token).status_code == 403   # not the owner's pages


def test_a_job_is_given_to_one_auditor_now_or_later_and_only_they_pick_it(app, client, make_user, sign_in):
    from app.models import User

    make_user()
    auditors(make_user)
    sign_in()
    buy(client)
    jean_id = User.query.filter_by(username="jean.h").one().id
    diane_id = User.query.filter_by(username="diane.m").one().id
    later = make_audit(client, title="Store room", assigned="later")               # made now, given later
    for_diane = make_audit(client, title="Shop floor", assigned=str(diane_id))
    assert later.assigned_id is None and for_diane.assigned_name == "Diane Mukamana"
    told = {(name(n.user_id), n.key) for n in Notification.query.filter_by(kind="audit")}
    assert told == {("diane.m", f"audit:{for_diane.id}:for:{diane_id}")}           # nobody told about the other yet

    jean, diane = login(app, "jean.h"), login(app, "diane.m")
    page = jean.get("/kigaliretail/audit-jobs/").get_data(as_text=True)
    assert "Store room" in page and "Not given to anyone yet" in page and "For Diane Mukamana" in page
    assert "Pick this job" not in page                                             # he sees both, can pick neither
    jean.post(job(later) + "/pick")
    jean.post(job(for_diane) + "/pick")
    assert db.session.get(BusinessAudit, later.id).auditor_id is None
    assert db.session.get(BusinessAudit, for_diane.id).auditor_id is None
    assert jean.get(job(later)).status_code == 302 and jean.post(job(later) + "/save", headers=AJAX, json={}).status_code == 403

    g.pop("_login_user", None)
    page = client.get(URL + later.token).get_data(as_text=True)
    assert 'data-open-modal="assignModal"' in page and 'id="assignModal"' in page   # Assign opens the pop-up
    client.post(URL + later.token + "/give", data={"assigned": str(jean_id)})       # the owner gives it to Jean
    assert db.session.get(BusinessAudit, later.id).assigned_name == "Jean Habimana"
    assert Notification.query.filter_by(key=f"audit:{later.id}:for:{jean_id}").count() == 1
    assert "Pick this job" in jean.get("/kigaliretail/audit-jobs/").get_data(as_text=True)
    diane.post(job(later) + "/pick")                                               # not hers
    assert db.session.get(BusinessAudit, later.id).auditor_id is None
    jean.post(job(later) + "/pick")
    diane.post(job(for_diane) + "/pick")
    assert db.session.get(BusinessAudit, later.id).auditor_name == "Jean Habimana"
    assert db.session.get(BusinessAudit, for_diane.id).auditor_name == "Diane Mukamana"
    assert jean.post(job(for_diane) + "/save", headers=AJAX, json={}).status_code == 403   # not his
    assert "Picked by Diane Mukamana" in jean.get("/kigaliretail/audit-jobs/").get_data(as_text=True)

    g.pop("_login_user", None)
    client.post(URL + later.token + "/give", data={"assigned": str(diane_id)})      # picked: stays Jean's
    page = client.get(URL + later.token).get_data(as_text=True)
    assert 'id="assignModal"' not in page and "disabled" in page.split("Assign</button>")[0][-400:]   # Assign is off
    assert db.session.get(BusinessAudit, later.id).assigned_name == "Jean Habimana"
    page = client.get(URL).get_data(as_text=True)                                  # the owner sees who picked what
    assert "picked by Diane Mukamana" in page and "picked by Jean Habimana" in page

def test_the_auditor_counts_signs_and_the_owner_corrects_stock(app, client, make_user, sign_in):
    make_user()
    auditors(make_user)
    sign_in()
    oil = buy(client)
    a = make_audit(client)
    c = login(app, "jean.h")
    assert c.post(job(a) + "/save", headers=AJAX, json={}).status_code == 403        # pick it first
    c.post(job(a) + "/pick")
    page = c.get(job(a)).get_data(as_text=True)
    assert "Oil filter" in page and "Books" not in page and "Jean Habimana" in page   # blind; signed by them
    line = a.expected["stock"][0]["id"]
    assert c.post(job(a) + "/save", json={}).status_code == 403                       # without the header
    res = c.post(job(a) + "/save", headers=AJAX, json={
        "stock": {line: {"count": "17", "damaged": "1", "note": "box wet"}}, "found": [{"name": "Tyre", "quantity": "2"}],
        "cash": [{"place": "Till", "amount": "120000"}], "checklist": {"c1": {"answer": "no", "note": "only when asked"}}})
    assert res.get_json()["ok"] and res.get_json()["done"] >= 3
    assert c.post(job(a) + "/save", headers=AJAX, json={"stock": {line: {"count": "1.5"}}}).status_code == 422

    jpg = BytesIO()
    Image.new("RGB", (2400, 1800), "orange").save(jpg, "JPEG")
    jpg.seek(0)
    up = c.post(job(a) + "/photos", headers=AJAX, data={"photo": (jpg, "shelf.jpg"), "target": f"stock:{line}"},
                content_type="multipart/form-data").get_json()
    assert up["ok"]
    photo = BusinessAuditPhoto.query.one()
    assert max(Image.open(BytesIO(photo.data)).size) == 1600 and c.get(up["url"]).status_code == 200
    assert login(app, "diane.m").get(up["url"]).status_code == 403                  # another auditor: no
    assert c.get(job(a) + "/sheet.pdf").data[:4] == b"%PDF"

    assert c.post(job(a) + "/submit", headers=AJAX, json={"signature": ""}).status_code == 422
    db.session.refresh(a)
    done = c.post(job(a) + "/submit", headers=AJAX, json={"answers": a.answers, "signature": signature()})
    assert done.get_json()["ok"]
    db.session.refresh(a)
    assert a.status == "submitted" and a.auditor_name == "Jean Habimana" and a.signature
    assert a.auditor_detail == "jean.h@example.com"                                   # from their account
    assert Notification.query.filter_by(kind="audit", key=f"audit:{a.id}:sent").count() == 1
    assert "Thank you" in c.get(job(a)).get_data(as_text=True)
    assert c.post(job(a) + "/save", headers=AJAX, json={}).status_code == 409         # locked once sent
    assert "Sent by you" in c.get("/kigaliretail/audit-jobs/").get_data(as_text=True)

    g.pop("_login_user", None)          # back to the owner
    client.post(URL + a.token + "/open")                                               # a sent job stays locked
    assert db.session.get(BusinessAudit, a.id).status == "submitted"
    page = client.get(URL + a.token).get_data(as_text=True)
    assert "Jean Habimana" in page and "Correct stock" in page and "Mark as reviewed" in page
    groups = client.get(URL).get_data(as_text=True)
    assert groups.index('id="sent"') < groups.index(a.title) and 'id="reviewed"' not in groups   # under Submitted
    client.post(URL + a.token + "/reviewed")                                           # read and checked
    db.session.refresh(a)
    assert a.reviewed_at and a.reviewed_by_name
    groups = client.get(URL).get_data(as_text=True)
    assert 'id="sent"' not in groups and groups.index('id="reviewed"') < groups.index(a.title)   # now under Reviewed
    pdf = client.get(URL + a.token + "/report.pdf")
    assert pdf.status_code == 200 and pdf.data[:4] == b"%PDF"
    xl = load_workbook(BytesIO(client.get(URL + a.token + "/report.xlsx").data))
    assert "Stock count" in xl.sheetnames
    assert client.get(URL + a.token + "/sheet.pdf").data[:4] == b"%PDF"

    before = profit_summary(oil.business_id)["cogs"]
    client.post(URL + a.token + "/apply")
    db.session.refresh(oil)
    move = StockMovement.query.filter_by(kind="audit").one()
    assert oil.quantity == 17 and move.quantity == -3 and move.total_cost == 3 * 11500
    page = client.get(URL + a.token).get_data(as_text=True)
    assert "Stock now matches the audit" in page and "In Stock now" in page
    assert profit_summary(oil.business_id)["cogs"] == before + 3 * 11500                       # shrinkage is a cost
    client.post(URL + a.token + "/apply")                                                       # only once
    assert StockMovement.query.filter_by(kind="audit").count() == 1

    client.post(URL + a.token + "/undo")                                                        # undo the correction
    db.session.refresh(oil)
    db.session.refresh(a)
    assert oil.quantity == 20 and StockMovement.query.filter_by(kind="audit").count() == 0 and a.applied_at is None
    assert profit_summary(oil.business_id)["cogs"] == before
    client.post(URL + a.token + "/apply")                                                       # and again
    move = StockMovement.query.filter_by(kind="audit").one()
    assert client.post(f"/kigaliretail/stock/purchases/{move.id}/edit", data={}).status_code == 404


def test_a_closed_job_can_be_neither_picked_nor_changed(app, client, make_user, sign_in):
    make_user()
    auditors(make_user)
    sign_in()
    buy(client)
    a = make_audit(client)
    jean = login(app, "jean.h")
    jean.post(job(a) + "/pick")
    g.pop("_login_user", None)
    client.post(URL + a.token + "/open")                                                        # close
    assert db.session.get(BusinessAudit, a.id).status == "closed"
    assert "closed" in jean.get(job(a)).get_data(as_text=True)
    assert jean.post(job(a) + "/save", headers=AJAX, json={}).status_code == 409
    g.pop("_login_user", None)
    client.post(URL + a.token + "/open")                                                        # open again: still his
    a = db.session.get(BusinessAudit, a.id)
    assert a.status == "open" and a.auditor_name == "Jean Habimana"
    assert jean.post(job(a) + "/save", headers=AJAX, json={}).get_json()["ok"]


def test_only_administrators_give_the_auditor_role_and_auditors_have_no_desktop_app(app, client, make_user, sign_in):
    from app.routes.api import no_desktop
    from app.models import User

    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    auditors(make_user)
    sign_in(username="aline.u")
    assert "Auditor — only the audit jobs" not in client.get("/kigaliretail/employees/").get_data(as_text=True)
    client.post("/firm/logout")
    sign_in()
    assert "Auditor — only the audit jobs" in client.get("/kigaliretail/employees/").get_data(as_text=True)
    jean = User.query.filter_by(username="jean.h").one()
    assert "don't have access to the Windows app" in no_desktop(jean.business, jean)


def test_an_auditor_signing_in_to_the_windows_app_is_told_to_use_a_browser(app, client, make_user):
    make_user(username="jean.h", role=Role.AUDITOR, name="Jean Habimana")
    from tests.conftest import PASSWORD
    from tests.test_api import desktop

    desktop(person="jean.h")                          # the business has the app, and he even holds one of its codes
    g.pop("_login_user", None)
    res = client.post("/api/v1/auth/password", json={"business": "kigaliretail", "username": "jean.h", "password": PASSWORD})
    assert res.status_code == 403 and res.get_json()["error"] == "no_desktop"
    assert "You are an auditor" in res.get_json()["message"] and "web browser" in res.get_json()["message"]


def test_stock_is_corrected_product_by_product(app, client, make_user, sign_in):
    make_user()
    auditors(make_user)
    sign_in()
    oil, tyre = buy(client), buy(client, name="Tyre", quantity="8", cost="40000")
    a = make_audit(client)
    c = login(app, "jean.h")
    c.post(job(a) + "/pick")
    lines = {x["name"]: x["id"] for x in a.expected["stock"]}
    c.post(job(a) + "/save", headers=AJAX, json={"stock": {lines["Oil filter"]: {"count": "18"}, lines["Tyre"]: {"count": "9"}}})
    c.post(job(a) + "/submit", headers=AJAX, json={"answers": db.session.get(BusinessAudit, a.id).answers,
                                                  "signature": signature()})
    g.pop("_login_user", None)                                                                  # the owner again
    page = client.get(URL + a.token).get_data(as_text=True)
    assert "Decision" in page and f"/lines/{lines['Oil filter']}/correct" in page

    client.post(URL + a.token + f"/lines/{lines['Oil filter']}/correct")                       # one product only
    db.session.refresh(oil), db.session.refresh(tyre), db.session.refresh(a)
    assert oil.quantity == 18 and tyre.quantity == 8 and a.applied_at is not None
    assert "1 of 2 differences corrected" in client.get(URL + a.token).get_data(as_text=True)
    client.post(URL + a.token + f"/lines/{lines['Oil filter']}/correct")                       # not twice
    assert StockMovement.query.filter_by(kind="audit").count() == 1

    client.post(URL + a.token + "/apply")                                                       # the other one
    db.session.refresh(tyre)
    assert tyre.quantity == 9 and StockMovement.query.filter_by(kind="audit").count() == 2

    client.post(URL + a.token + f"/lines/{lines['Oil filter']}/undo")                          # undo one
    db.session.refresh(oil), db.session.refresh(tyre), db.session.refresh(a)
    assert oil.quantity == 20 and tyre.quantity == 9 and a.applied_at is not None
    client.post(URL + a.token + "/undo")                                                        # and the rest
    db.session.refresh(tyre), db.session.refresh(a)
    assert tyre.quantity == 8 and a.applied_at is None and StockMovement.query.filter_by(kind="audit").count() == 0


def test_a_team_member_made_auditor_is_signed_out_of_the_windows_app_and_back_once_changed(app, client, make_user):
    from app.models import User
    from tests.test_api import API, api_sign_in, auth

    make_user()
    make_user(username="aline.u", role=Role.ADMIN, name="Aline Uwase")
    token = api_sign_in(client, username="aline.u")                    # an administrator, signed in to the app
    assert client.get(f"{API}/me", headers=auth(token)).status_code == 200
    aline = User.query.filter_by(username="aline.u").one()
    aline.role = Role.AUDITOR                                          # another administrator makes her the auditor
    db.session.commit()
    g.pop("_login_user", None)
    res = client.get(f"{API}/me", headers=auth(token))
    assert res.status_code == 401 and "You are an auditor" in res.get_json()["message"]
    aline.role = Role.ADMIN                                            # done: back to administrator
    db.session.commit()
    g.pop("_login_user", None)
    assert api_sign_in(client, username="aline.u")                    # her desktop app code is still hers
