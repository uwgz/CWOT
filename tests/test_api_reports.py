"""The desktop app's Reports (business reports, work reports, trackers, punch), Documents and Notes."""
from io import BytesIO

from flask import g

from app.extensions import db
from app.models import Attendance, BusinessDocument, BusinessTracker, Quote, Role, WorkReport, WorkReportForm
from tests.test_api import API, api_sign_in, auth, get
from tests.test_api_pages import post

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200


def multipart(client, path, token, data):
    g.pop("_login_user", None)
    return client.post(API + path, headers=auth(token), data=data, content_type="multipart/form-data")


def test_business_reports_and_data_downloads(client, make_user):
    make_user()
    token = api_sign_in(client)
    page = get(client, "/reports", token).get_json()
    assert {"profit", "sales", "attendance"} <= {r["key"] for r in page["reports"]} and page["exports"]
    res = get(client, "/web/reports/download?report=sales&period=this_month&format=pdf", token)
    assert res.status_code == 200 and res.data[:4] == b"%PDF"
    res = get(client, "/web/reports/data?data=sales&period=this_month&format=xlsx", token)
    assert res.status_code == 200 and res.data[:2] == b"PK"
    res = get(client, "/web/reports/download?report=sales&period=custom&start=2026-05-02&end=2026-05-01&format=pdf", token)
    assert res.status_code == 422 and "before the start" in res.get_json()["message"]


def test_staff_send_a_work_report_and_the_admin_reads_it(client, make_user):
    make_user()
    make_user(username="aline.u", role=Role.STAFF, name="Aline Uwase", email="aline@example.com")
    staff = api_sign_in(client, username="aline.u")
    mine = get(client, "/work-reports", staff).get_json()
    assert mine["admin"] is False and mine["mine"]
    daily = next(m["form"] for m in mine["mine"] if m["form"]["frequency"] == "daily")
    form = get(client, f"/work-reports/form/{daily['code']}", staff).get_json()
    first = form["questions"][0]["id"]
    res = multipart(client, f"/web/work-reports/{daily['code']}", staff,
                    {f"q_{first}": "Good", "files": [(BytesIO(PNG), "notebook.png")]})
    assert res.get_json()["ok"], res.get_json()
    report = WorkReport.query.one()
    view = get(client, f"/work-reports/r/{report.code}", staff).get_json()
    assert view["can_change"] and view["files"][0]["image"]
    assert get(client, f"/web/work-reports/file/{report.files[0].code}", staff).data == PNG

    admin = api_sign_in(client)
    page = get(client, "/work-reports", admin).get_json()
    assert page["admin"] and page["reports"][0]["code"] == report.code
    builder = get(client, f"/work-reports/builder/{daily['code']}", admin).get_json()
    assert builder["questions"] and builder["staff"][0]["name"] == "Aline Uwase"
    res = post(client, f"/web/work-reports/{daily['code']}/step/questions", admin, {
        "questions": '[{"id": "d1", "kind": "text", "label": "How was the day?", "required": true}]'})
    assert res.get_json()["ok"], res.get_json()
    res = post(client, "/web/work-reports/new", admin, {"title": "", "frequency": "daily", "days": [0]})
    assert res.status_code == 422 and res.get_json()["errors"]["error"]
    res = post(client, "/web/work-reports/new", admin, {"title": "Stock room", "frequency": "daily", "days": [0]}).get_json()
    code = res["location"].split("next=")[1]
    draft = next(f for f in get(client, "/work-reports", admin).get_json()["forms"] if f["code"] == code)
    assert draft["draft"] and [s["key"] for s in draft["steps"] if not s["done"]] == ["who", "questions"]
    assert post(client, f"/web/work-reports/r/{report.code}/delete", admin, {}).get_json()["ok"]
    assert WorkReport.query.count() == 0
    assert post(client, f"/web/work-reports/{daily['code']}/active", admin, {}).get_json()["ok"]
    assert WorkReportForm.query.filter_by(code=daily["code"]).one().is_active is False


def test_trackers_and_punch(client, make_user):
    make_user()
    token = api_sign_in(client)
    made = post(client, "/trackers", token, {"title": "Branches 2026"}).get_json()
    t = get(client, f"/trackers/{made['code']}", token).get_json()
    data = t["data"]
    data["rows"][0]["label"] = "Kigali"
    data["rows"][0]["cells"] = {data["columns"][0]["id"]: 500000}
    assert post(client, f"/trackers/{made['code']}", token, {"data": data, "title": "Branches"}).get_json()["ok"]
    listed = get(client, "/trackers", token).get_json()["trackers"]
    assert listed[0]["title"] == "Branches" and listed[0]["last_total_text"] == "+5,000"
    assert post(client, f"/trackers/{made['code']}/delete", token, {}).get_json()["ok"]
    assert BusinessTracker.query.count() == 0

    state = post(client, "/punch", token, {"action": "in"}).get_json()
    assert state["in"] is True and Attendance.query.count() == 1
    again = post(client, "/punch", token, {"action": "in"}).get_json()       # a second tap does nothing
    assert again["in"] is True and Attendance.query.count() == 1
    out = post(client, "/punch", token, {"action": "out"}).get_json()
    assert out["in"] is False and out["team"]["days"][0]["rows"][0]["status"] == "done"


def test_documents_and_notes(client, make_user):
    make_user()
    token = api_sign_in(client)
    res = multipart(client, "/web/documents/upload", token, {"title": "Lease", "visibility": "all", "note": "",
                                                            "file": (BytesIO(PDF), "lease.pdf")})
    assert res.get_json()["ok"], res.get_json()
    doc = BusinessDocument.query.one()
    page = get(client, "/documents", token).get_json()
    assert page["documents"][0]["title"] == "Lease" and page["documents"][0]["opens"] and page["can_upload"]
    assert page["payments"]["details"] == [] and page["payments"]["owners"] and "Bank" in page["payments"]["kinds"]
    assert get(client, f"/web/documents/{doc.id}/file", token).data == PDF
    assert post(client, f"/web/documents/{doc.id}/edit", token, {"title": "Shop lease", "visibility": "manager"}).get_json()["ok"]
    assert db.session.get(BusinessDocument, doc.id).visibility == "manager"
    res = multipart(client, "/web/documents/upload", token, {"title": "Fake", "visibility": "all",
                                                            "file": (BytesIO(b"nope"), "x.pdf")})
    assert res.status_code == 422 and res.get_json()["errors"]["file"]
    assert post(client, f"/web/documents/{doc.id}/delete", token, {}).get_json()["ok"]

    notes = get(client, "/notes?lang=fr", token).get_json()
    assert any(s["id"] == "profit" for s in notes["sections"])
    assert any(t["tree"] for s in notes["sections"] for t in s["terms"])
    assert notes["capacity"] is not None and notes["can_edit_quotes"]
    assert post(client, "/web/notes/quotes", token, {"text": "Serve every customer well.", "author": "Us"}).get_json()["ok"]
    q = Quote.query.one()
    assert get(client, "/notes", token).get_json()["quote"]["text"] == "Serve every customer well."
    assert post(client, f"/web/notes/quotes/{q.id}/edit", token, {"text": "Serve every customer very well.", "author": ""}).get_json()["ok"]
    assert post(client, f"/web/notes/quotes/{q.id}/delete", token, {}).get_json()["ok"]
