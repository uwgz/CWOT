from app.extensions import db
from app.models import Employee, Role


def people(user, *names):
    out = []
    for first in names:
        e = Employee(business_id=user.business_id, first_name=first, last_name="X", job_title="Staff", salary=0)
        db.session.add(e)
        out.append(e)
    db.session.commit()
    return out


def test_org_chart_shows_who_reports_to_whom(client, make_user, sign_in):
    boss = make_user()
    jody, aline, kevin = people(boss, "Jody", "Aline", "Kevin")
    sign_in()
    assert client.post(f"/kigaliretail/org-chart/{aline.id}/manager", data={"manager_id": str(jody.id)}).status_code == 302
    client.post(f"/kigaliretail/org-chart/{kevin.id}/manager", data={"manager_id": str(aline.id)})
    assert db.session.get(Employee, kevin.id).manager.first_name == "Aline"
    page = client.get("/kigaliretail/org-chart/").data
    assert b"Reports to Aline" in page and b"Reports to Jody" in page

    # No loops: Jody can't report to Kevin (Kevin is already in Jody's team)
    client.post(f"/kigaliretail/org-chart/{jody.id}/manager", data={"manager_id": str(kevin.id)})
    assert db.session.get(Employee, jody.id).manager_id is None
    client.post(f"/kigaliretail/org-chart/{jody.id}/manager", data={"manager_id": str(jody.id)})     # nor to themselves
    assert db.session.get(Employee, jody.id).manager_id is None

    client.post(f"/kigaliretail/org-chart/{kevin.id}/manager", data={"manager_id": ""})              # back to the top
    assert db.session.get(Employee, kevin.id).manager_id is None


def test_org_chart_permissions_and_other_business(client, make_user, sign_in):
    boss = make_user()
    make_user(username="vera.v", role=Role.VIEW_ONLY, name="Vera V")
    (mine,) = people(boss, "Aline")
    outsider = make_user(business="Other Shop", username="boss")
    (theirs,) = people(outsider, "Paul")

    sign_in(username="vera.v")
    assert client.get("/kigaliretail/org-chart/").status_code == 200                               # everyone can look
    assert client.post(f"/kigaliretail/org-chart/{mine.id}/manager", data={"manager_id": ""}).status_code == 403
    client.post("/firm/logout")

    sign_in()
    assert client.post(f"/kigaliretail/org-chart/{theirs.id}/manager", data={"manager_id": ""}).status_code == 404
    client.post(f"/kigaliretail/org-chart/{mine.id}/manager", data={"manager_id": str(theirs.id)})  # can't pick someone elsewhere
    assert db.session.get(Employee, mine.id).manager_id is None
