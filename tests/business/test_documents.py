"""Business documents: who can see each one (everyone / managers / administrators / one person and higher roles)."""
from io import BytesIO

from app.extensions import db
from app.models import BusinessDocument, Employee, Notification, Role

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n"
URL = "/kigaliretail/documents/"


def employee_for(user, job="Cashier"):
    first, _, last = user.full_name.partition(" ")
    e = Employee(business_id=user.business_id, first_name=first, last_name=last or "X", job_title=job, salary=0, user_id=user.id)
    db.session.add(e)
    db.session.commit()
    return e


def upload(client, title="Trading licence", visibility="all", employee_id="", content=PDF, name="licence.pdf"):
    return client.post(URL + "upload", content_type="multipart/form-data",
                       data={"title": title, "visibility": visibility, "employee_id": str(employee_id), "note": "Kept for the tax office",
                             "file": (BytesIO(content), name)})


def doc(title):
    return BusinessDocument.query.filter_by(title=title).one()


def team(make_user):
    """An administrator, a manager, two staff (Marie has a contract), and a view-only member."""
    boss = make_user()
    people = {"boss": boss,
              "manager": make_user(username="aline.m", role=Role.MANAGER, name="Aline Mukamana"),
              "marie": make_user(username="marie.u", role=Role.STAFF, name="Marie Uwera"),
              "eric": make_user(username="eric.n", role=Role.STAFF, name="Eric Ndoli"),
              "viewer": make_user(username="vio.v", role=Role.VIEW_ONLY, name="Vio V")}
    return people


def test_who_sees_what(client, make_user, sign_in):
    t = team(make_user)
    marie = employee_for(t["marie"])
    sign_in()
    for title, vis, emp in (("Licence", "all", ""), ("Price list", "manager", ""), ("Bank statements", "admin", ""),
                            ("Contract — Marie", "person", marie.id)):
        assert upload(client, title=title, visibility=vis, employee_id=emp).status_code == 302
    sees = {name: sorted(d.title for d in BusinessDocument.query.all() if d.can_see(u)) for name, u in t.items()}
    assert sees["boss"] == ["Bank statements", "Contract — Marie", "Licence", "Price list"]
    assert sees["manager"] == ["Contract — Marie", "Licence", "Price list"]          # higher than staff Marie
    assert sees["marie"] == ["Contract — Marie", "Licence"]                           # her own contract
    assert sees["eric"] == ["Licence"]                                                # same level as Marie: no
    assert sees["viewer"] == ["Licence"]


def test_pages_and_files_follow_the_rules(client, make_user, sign_in):
    t = team(make_user)
    marie = employee_for(t["marie"])
    sign_in()
    upload(client, title="Contract — Marie", visibility="person", employee_id=marie.id)
    contract = doc("Contract — Marie")
    client.post("/firm/logout")

    sign_in(username="marie.u")
    assert "Contract — Marie" in client.get(URL).get_data(as_text=True)
    res = client.get(f"{URL}{contract.id}/file")
    assert res.status_code == 200 and res.data == PDF and res.headers["Content-Disposition"].startswith("inline")
    assert res.headers["X-Content-Type-Options"] == "nosniff" and "no-store" in res.headers["Cache-Control"]
    assert client.get(f"{URL}{contract.id}/file?download=1").headers["Content-Disposition"].startswith("attachment")
    client.post("/firm/logout")

    sign_in(username="eric.n")
    assert "Contract — Marie" not in client.get(URL).get_data(as_text=True)
    assert client.get(f"{URL}{contract.id}/file").status_code == 404                   # not even "forbidden"
    assert client.post(f"{URL}{contract.id}/delete").status_code == 403               # staff can't change anything


def test_someone_without_a_sign_in_counts_as_staff(client, make_user, sign_in):
    t = team(make_user)
    driver = Employee(business_id=t["boss"].business_id, first_name="Kevin", last_name="Ndoli", job_title="Driver", salary=0)
    db.session.add(driver)
    db.session.commit()
    sign_in()
    upload(client, title="Contract — Kevin", visibility="person", employee_id=driver.id)
    contract = doc("Contract — Kevin")
    assert contract.can_see(t["manager"]) and not contract.can_see(t["eric"]) and not contract.can_see(t["viewer"])


def test_a_document_for_a_manager(client, make_user, sign_in):
    t = team(make_user)
    other_manager = make_user(username="paul.m", role=Role.MANAGER, name="Paul M")
    aline = employee_for(t["manager"], job="Shop manager")
    sign_in()
    upload(client, title="Contract — Aline", visibility="person", employee_id=aline.id)
    contract = doc("Contract — Aline")
    assert contract.can_see(t["manager"]) and contract.can_see(t["boss"]) and not contract.can_see(other_manager)


def test_the_person_is_told(app, client, make_user, sign_in):
    t = team(make_user)
    marie = employee_for(t["marie"])
    sign_in()
    upload(client, title="Contract — Marie", visibility="person", employee_id=marie.id)
    note = Notification.query.filter_by(user_id=t["marie"].id, kind="document").one()
    assert note.title == "A document for you: Contract — Marie"
    assert any(m["to"] == t["marie"].email and "a document for you" in m["subject"] for m in app.extensions["mail_outbox"])


def test_only_real_files(client, make_user, sign_in):
    make_user()
    sign_in()
    res = upload(client, content=b"MZ\x90\x00 not a pdf", name="licence.pdf")
    assert res.status_code == 422 and b"real .pdf" in res.data
    res = upload(client, name="virus.exe")
    assert res.status_code == 422 and b"Upload a PDF" in res.data
    res = upload(client, content=b"%PDF" + b"x" * 3_000_001)
    assert res.status_code == 422 and b"too big" in res.data
    res = upload(client, visibility="person", employee_id="")
    assert res.status_code == 422 and b"Choose the person" in res.data
    assert BusinessDocument.query.count() == 0


def test_who_may_upload_and_change(client, make_user, sign_in):
    t = team(make_user)
    boss_employee = employee_for(t["boss"], job="Owner")
    sign_in()
    upload(client, title="Owner's file", visibility="all")
    client.post("/firm/logout")

    sign_in(username="aline.m")                                                        # a manager
    assert upload(client, title="Secret", visibility="admin").status_code == 422      # can't hide it from themselves
    res = upload(client, title="For the boss", visibility="person", employee_id=boss_employee.id)
    assert res.status_code == 422                                                      # can't pick an administrator
    assert upload(client, title="Rota", visibility="manager").status_code == 302
    mine, theirs = doc("Rota"), doc("Owner's file")
    res = client.post(f"{URL}{mine.id}/edit", data={"document_id": mine.id, "title": "Rota — December",
                                                   "visibility": "all", "employee_id": "", "note": "December shifts"})
    assert res.status_code == 302 and db.session.get(BusinessDocument, mine.id).title == "Rota — December"
    client.post(f"{URL}{theirs.id}/delete")                                            # not theirs: kept
    assert db.session.get(BusinessDocument, theirs.id) is not None
    client.post(f"{URL}{mine.id}/delete")
    assert db.session.get(BusinessDocument, mine.id) is None
    client.post("/firm/logout")

    sign_in(username="marie.u")                                                        # staff
    assert upload(client, title="Mine").status_code == 403


def test_documents_belong_to_one_business(client, make_user, sign_in):
    make_user()
    other = make_user(business="Kigali Agro", username="eric.k", name="Eric K")
    theirs = BusinessDocument(business_id=other.business_id, title="Agro licence", filename="a.pdf", mime="application/pdf",
                              size=len(PDF), data=PDF, visibility="all")
    db.session.add(theirs)
    db.session.commit()
    sign_in()
    assert client.get(f"{URL}{theirs.id}/file").status_code == 404
    assert b"Agro licence" not in client.get(URL).data
