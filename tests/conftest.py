import pytest
from flask import current_app

from app import create_app
from app.extensions import db
from app.models import Business, Role, User

PASSWORD = "Secret123!"
AUTO = object()


def take_code():
    """The 6-digit sign-in code from the last code email, removed from the test outbox (so tests that count
    emails only see the emails they are about)."""
    outbox = current_app.extensions.setdefault("mail_outbox", [])
    for i in range(len(outbox) - 1, -1, -1):
        subject = outbox[i]["subject"]
        if subject.startswith("Your ") and " sign-in code: " in subject:     # "Your Kigali Retail sign-in code: 123456"
            return outbox.pop(i)["subject"].rsplit(": ", 1)[1]
    raise AssertionError("No sign-in code was emailed")


def code_address(prefix="/firm"):
    """Where the code is typed: /<business>/login/code/, /<person>/login/code/ or /altar/login/code (platform):
    the address of whoever was sent the last code."""
    from app.models import LoginCode, PersonalUser

    kind = {"/firm": "business", "/private": "personal", "/altar": "platform"}[prefix]
    if kind == "platform":
        return "/altar/login/code"
    row = LoginCode.query.filter_by(kind=kind).order_by(LoginCode.id.desc()).first()
    if row is None:
        return "/firm/login" if kind == "business" else "/private/login"
    if kind == "business":
        return f"/{db.session.get(User, row.account_id).business.company.username}/login/code/"   # (branches: the company's)
    return f"/{db.session.get(PersonalUser, row.account_id).username}/login/code/"


def enter_code(client, prefix="/firm", follow=False):
    """Second sign-in step: type the code from the email. prefix: /b business, /p personal, /i platform."""
    return client.post(code_address(prefix), data={"code": take_code()}, follow_redirects=follow)


@pytest.fixture
def app(tmp_path):
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_user(app):
    """make_user(business="Kigali Retail", username="jody.d", role=Role.ADMIN, must_change=False)
    Everyone gets an email (jody.d@example.com) because signing in needs the emailed code; email=None for none."""

    def _make(business="Kigali Retail", username="jody.d", role=Role.ADMIN, password=PASSWORD, must_change=False, name="Jody D",
              email=AUTO):
        biz = Business.find(Business.make_username(business)) or Business.create(business)
        _general_goods(biz)
        email = f"{username}@example.com" if email is AUTO else email
        user = User.create(biz, username, name, password, role=role, email=email, must_change_password=must_change)
        db.session.commit()
        return user

    return _make


def _general_goods(biz):
    """Every test business has a "General goods" product type (administrators add types in Settings)."""
    from app.models import ProductType

    company = biz.company
    if not ProductType.query.filter_by(business_id=company.id, name="General goods").first():
        db.session.add(ProductType(business_id=company.id, name="General goods"))
        db.session.flush()


def general(business="kigaliretail"):
    """The id of a test business's "General goods" type, for the forms that ask for a product type."""
    from app.models import ProductType

    biz = Business.find(business)
    found = ProductType.query.filter_by(business_id=biz.company.id, name="General goods").first() if biz else None
    return str(found.id) if found else ""


@pytest.fixture
def sign_in(client):
    """Run the sign-in steps (business, password, emailed code); returns the final response (redirects followed)."""

    def _sign_in(business="Kigali Retail", username="jody.d", password=PASSWORD, follow=True):
        client.post("/firm/login", data={"business": Business.make_username(business)})  # "Kigali Retail" -> kigaliretail
        res = client.post(f"/{Business.make_username(business)}/login/", data={"username": username, "password": password})
        if res.status_code != 302 or not res.headers["Location"].endswith("/login/code/"):
            return res                                   # wrong password, locked …: no code was sent
        return enter_code(client, "/firm", follow=follow)

    return _sign_in
