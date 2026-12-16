"""The business's own logo and contact details (Settings, managers and admins) and everyone's profile picture."""
from io import BytesIO

from PIL import Image

from app.extensions import db
from app.models import Business, Role, User

SETTINGS = "/kigaliretail/settings/"


def picture(fmt="PNG", size=(800, 400), color=(15, 108, 189, 255)):
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", size, color if fmt == "PNG" else color[:3])
    out = BytesIO()
    img.save(out, fmt)
    return out.getvalue()


def upload(client, url, field, content, name="logo.png"):
    return client.post(url, content_type="multipart/form-data", data={field: (BytesIO(content), name)})


def test_a_manager_uploads_the_logo_and_everyone_sees_it(client, make_user, sign_in):
    boss = make_user()
    make_user(username="aline.m", role=Role.MANAGER, name="Aline M")
    sign_in(username="aline.m")
    assert upload(client, SETTINGS + "logo", "logo", picture()).status_code == 302
    business = db.session.get(Business, boss.business_id)
    assert business.logo_version == 1
    stored = Image.open(BytesIO(business.logo))
    assert stored.format == "PNG" and max(stored.size) <= 600           # made small
    page = client.get("/kigaliretail/stock/").get_data(as_text=True)
    assert "/media/logo/kigaliretail.png?v=1" in page                     # in the title bar, instead of CountWell One's
    client.post("/firm/logout")
    res = client.get("/media/logo/kigaliretail.png?v=1")                  # public: the sign-in page shows it
    assert res.status_code == 200 and res.mimetype == "image/png" and "immutable" in res.headers["Cache-Control"]
    client.post("/firm/login", data={"business": "kigaliretail"})
    assert b"/media/logo/kigaliretail.png" in client.get("/kigaliretail/login/").data


def test_only_pictures_are_accepted(client, make_user, sign_in):
    user = make_user()
    sign_in()
    res = upload(client, SETTINGS + "logo", "logo", b"<svg onload='alert(1)'></svg>", name="logo.png")
    assert res.status_code == 422 and b"isn&#39;t a picture" in res.data
    res = upload(client, SETTINGS + "logo", "logo", b"", name="")
    assert res.status_code == 422
    assert db.session.get(Business, user.business_id).logo_version is None
    assert client.get("/media/logo/kigaliretail.png").status_code == 404


def test_remove_the_logo(client, make_user, sign_in):
    user = make_user()
    sign_in()
    upload(client, SETTINGS + "logo", "logo", picture("JPEG"), name="logo.jpg")
    client.post(SETTINGS + "logo/delete")
    business = db.session.get(Business, user.business_id)
    assert business.logo_version is None and business.logo is None
    assert b"img/logo.svg" in client.get("/kigaliretail/stock/").data


def test_staff_cannot_change_the_logo_or_details(client, make_user, sign_in):
    make_user()
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in(username="marie.u")
    assert upload(client, SETTINGS + "logo", "logo", picture()).status_code == 403
    assert client.post(SETTINGS + "details", data={"contact_phone": "1"}).status_code == 403


def test_contact_details(client, make_user, sign_in):
    user = make_user()
    sign_in()
    res = client.post(SETTINGS + "details", data={"contact_phone": " +250 788 000 000 ", "contact_email": "not-an-email",
                                                 "contact_address": "", "tax_id": ""})
    assert res.status_code == 422 and b"valid email" in res.data
    client.post(SETTINGS + "details", data={"contact_phone": "+250 788 000 000", "contact_email": "info@kigali.rw",
                                           "contact_address": "KN 4 Ave, Kigali", "tax_id": "102345678"})
    business = db.session.get(Business, user.business_id)
    assert (business.contact_phone, business.contact_email, business.tax_id) == ("+250 788 000 000", "info@kigali.rw", "102345678")


def test_everyone_sets_their_own_profile_picture(client, make_user, sign_in):
    make_user()
    marie = make_user(username="marie.u", role=Role.VIEW_ONLY, name="Marie U")
    sign_in(username="marie.u")
    assert upload(client, "/firm/account/photo", "photo", picture(size=(300, 500)), name="me.png").status_code == 302
    marie = db.session.get(User, marie.id)
    stored = Image.open(BytesIO(marie.photo))
    assert marie.photo_version == 1 and stored.format == "JPEG" and stored.size == (256, 256)
    url = f"/media/photo/{marie.id}.jpg?v=1"
    assert url in client.get("/kigaliretail/notes/").get_data(as_text=True)          # in the title bar
    assert client.get(url).status_code == 200
    client.post("/firm/account/photo/delete")
    assert db.session.get(User, marie.id).photo_version is None


def test_profile_pictures_stay_inside_the_business(client, make_user, sign_in):
    make_user()
    other = make_user(business="Kigali Agro", username="eric.k", name="Eric K")
    other.photo, other.photo_version = picture("JPEG"), 1
    db.session.commit()
    assert client.get(f"/media/photo/{other.id}.jpg").status_code == 404           # not signed in
    sign_in()
    assert client.get(f"/media/photo/{other.id}.jpg").status_code == 404           # another business
