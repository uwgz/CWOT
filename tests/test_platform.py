import html
import re

from app.models import Business, Employee, PlatformAdmin, Role, User
from tests.conftest import enter_code

EMAIL, PASSWORD = "platform@example.com", "Platform-Test-123"   # TestingConfig in config.py


def platform_sign_in(client, password=PASSWORD):
    """Password, then the 6-digit code from the email. Returns the last response."""
    res = client.post("/altar/login", data={"email": EMAIL, "password": password})
    if res.status_code == 302 and res.headers["Location"].endswith("/altar/login/code"):
        return enter_code(client, "/altar")
    return res


def new_business(**overrides):
    data = {"name": "Kigali Fresh Ltd", "username": "kigalifresh", "admin_name": "Marie Uwera", "admin_email": "marie@example.com"}
    data.update(overrides)
    return data


def test_platform_sign_in(client):
    assert client.get("/altar/").headers["Location"].startswith("/altar/login")
    assert b"Wrong email or password" in platform_sign_in(client, "nope").data
    res = platform_sign_in(client)
    assert res.status_code == 302 and res.headers["Location"].endswith("/altar/")
    assert client.get("/altar/").status_code == 200
    assert PlatformAdmin.query.one().email == EMAIL          # created from the settings on first sign-in


def test_business_users_cannot_open_platform(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/altar/").status_code == 302


def test_create_business_and_its_admin_signs_in(client):
    platform_sign_in(client)
    res = client.post("/altar/businesses", data=new_business())
    assert res.status_code == 200 and b"Kigali Fresh Ltd is ready" in res.data
    business = Business.query.filter_by(username="kigalifresh").one()
    admin = User.query.filter_by(business_id=business.id).one()
    assert admin.role == Role.ADMIN and admin.username == "marie.uwera" and admin.must_change_password
    assert Employee.query.filter_by(user_id=admin.id).one().email == "marie@example.com"

    # the page writes & as &amp; (HTML), so turn it back into the real password
    password = html.unescape(re.search(rb"Temporary password</span><code>([^<]+)</code>", res.data).group(1).decode())
    client.post("/altar/logout")
    client.post("/firm/login", data={"business": "kigalifresh"})
    client.post("/kigalifresh/login/", data={"username": "marie.uwera", "password": password})
    res = enter_code(client)
    assert res.headers["Location"].endswith("/firm/account/password")               # must choose their own


def test_create_business_validation(client):
    platform_sign_in(client)
    client.post("/altar/businesses", data=new_business())
    res = client.post("/altar/businesses", data=new_business(name="Other", admin_email="x@example.com"))
    assert res.status_code == 422 and b"already taken" in res.data
    res = client.post("/altar/businesses", data=new_business(username="kigali fresh", admin_email=""))
    assert res.status_code == 422 and b"one word" in res.data and b"Enter their email" in res.data


def test_switch_business_off(client, make_user):
    make_user()
    platform_sign_in(client)
    business = Business.find("kigaliretail")
    client.post(f"/altar/businesses/{business.id}/active")
    client.post("/altar/logout")
    res = client.post("/firm/login", data={"business": "kigaliretail"})
    assert b"switched off" in res.data


def test_platform_lockout(client, app):
    platform_sign_in(client)                                   # creates the account
    client.post("/altar/logout")
    for _ in range(app.config["MAX_FAILED_LOGINS"]):
        platform_sign_in(client, "wrong")
    assert b"Too many wrong attempts" in platform_sign_in(client).data   # even the right password waits


def test_the_platform_administrator_sets_their_name_and_picture(client):
    from io import BytesIO

    from PIL import Image

    from app.models import PlatformAdmin

    platform_sign_in(client)
    page = client.get("/altar/").get_data(as_text=True)
    assert 'data-open-modal="profileModal"' in page and "Open CountWell Personal" not in page   # (gone from the menu)
    jpg = BytesIO()
    Image.new("RGB", (600, 400), "teal").save(jpg, "JPEG")
    jpg.seek(0)
    res = client.post("/altar/profile", data={"full_name": "  Jean   Habimana ", "photo": (jpg, "me.jpg"), "next": "/altar/settings"},
                      content_type="multipart/form-data")
    assert res.status_code == 302 and res.headers["Location"].endswith("/altar/settings")
    admin = PlatformAdmin.query.one()
    assert admin.full_name == "Jean Habimana" and admin.photo_version == 1
    page = client.get("/altar/").get_data(as_text=True)
    assert "Jean Habimana" in page and "/altar/profile/photo.jpg" in page                 # the name, not the username
    assert client.get("/altar/profile/photo.jpg").data[:2] == b"\xff\xd8"
    client.post("/altar/profile", data={"full_name": "Jean Habimana", "remove": "1"})
    assert PlatformAdmin.query.one().photo_version is None
    assert client.get("/altar/profile/photo.jpg").status_code == 404


def test_the_platform_renames_a_business_everywhere(client, make_user):
    from app.models import Business
    from app.utils import branches

    make_user()                                                   # Kigali Retail (kigaliretail)
    company = Business.query.filter_by(username="kigaliretail").one()
    branch = branches.create(company, name="Nyamata", slug="nyamata")
    from app.extensions import db
    db.session.commit()
    platform_sign_in(client)
    page = client.get("/altar/").get_data(as_text=True)
    assert 'data-open-modal="renameModal"' in page and "/altar/businesses/kigaliretail/rename" in page
    client.post("/altar/businesses/kigaliretail/rename", data={"name": "x"})            # too short: unchanged
    assert db.session.get(Business, company.id).name == "Kigali Retail"
    client.post("/altar/businesses/kigaliretail/rename", data={"name": "  One   Transport LTD "})
    assert db.session.get(Business, company.id).name == "One Transport LTD"
    assert db.session.get(Business, branch.id).name == "One Transport LTD"            # its branches too
    assert db.session.get(Business, company.id).username == "kigaliretail"            # the sign-in stays
