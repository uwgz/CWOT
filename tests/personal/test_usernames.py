"""CountWell Personal usernames: made from the email (never numbers), the first part of every signed-in address."""
import pytest

from app.extensions import db
from app.models import Business, PersonalUser
from app.models.personal import username as usernames
from tests.personal.test_pages import EMAIL, PASSWORD, person, signed_in  # noqa: F401  (fixtures)
from tests.conftest import enter_code
from tests.test_platform import platform_sign_in


def new_person(client, name, email, username=""):
    return client.post("/altar/personal", data={"name": name, "email": email, "currency": "RWF", "username": username})


def test_made_from_the_email_then_the_name_never_numbers():
    tries = usernames.candidates("Jean Habimana", "jean.habimana@gmail.com")
    assert tries[:4] == ["jean.habimana", "habimana.jean", "jn.habimana", "jean.hbmn"]
    assert all(c.replace(".", "").isalpha() and "." in c for c in tries)
    assert usernames.candidates("Amina K", "amina@example.com")[0] == "amina.k"
    taken = {"jean.habimana", "habimana.jean", "jn.habimana"}
    assert usernames.pick("Jean Habimana", "x@y.z", lambda names: taken & set(names)) == "jean.hbmn"
    everything = lambda names: set(names) - {"jean.habimana.c"}                          # noqa: E731
    assert usernames.pick("Jean Habimana", "jean.habimana@y.z", everything) == "jean.habimana.c"
    assert usernames.problem("jean4") and usernames.problem("jean") and usernames.problem("a.b.")
    assert usernames.problem("marie.uwera") is None


def test_a_business_username_never_looks_like_a_personal_one():
    assert Business.username_problem("marie.uwera")                    # businesses: no dot; people: always one


def test_the_platform_gives_one_and_a_second_jean_habimana_gets_another(app, client):
    platform_sign_in(client)
    assert new_person(client, "Jean Habimana", "jean.habimana@gmail.com").status_code == 200
    res = new_person(client, "Jean Habimana", "jean.habimana@protonmail.com")
    assert res.status_code == 200 and b"/habimana.jean/" in res.data
    names = {u.email: u.username for u in PersonalUser.query.all()}
    assert names == {"jean.habimana@gmail.com": "jean.habimana", "jean.habimana@protonmail.com": "habimana.jean"}
    assert b"habimana.jean" in client.get("/altar/personal").data


def test_the_platform_can_type_one(client):
    platform_sign_in(client)
    assert new_person(client, "Marie Uwera", "m@example.com", "Marie.U").status_code == 200
    assert PersonalUser.query.filter_by(email="m@example.com").one().username == "marie.u"
    res = new_person(client, "Marie Uwera", "m2@example.com", "marie.u")
    assert res.status_code == 422 and b"is taken" in res.data and b"marie.uwera" in res.data       # a free one
    assert new_person(client, "Marie Uwera", "m3@example.com", "marie2").status_code == 422      # no numbers
    assert PersonalUser.query.count() == 1


def test_pages_live_under_the_username(client, signed_in, person):  # noqa: F811
    assert client.get("/amina.k/loans").status_code == 200
    assert client.get("/private/loans").status_code == 404                  # the old addresses are gone
    assert client.get("/private/dashboard").status_code == 404
    page = client.get("/amina.k/dashboard").get_data(as_text=True)
    assert 'href="/amina.k/transactions"' in page and "/private/transactions" not in page


def test_someone_elses_address_opens_your_own_page(client, signed_in, person):  # noqa: F811
    other = PersonalUser(name="Jean Bosco", email="jean@example.com")
    other.set_password(PASSWORD)
    db.session.add(other)
    db.session.commit()
    assert other.username == "jean.bosco"
    res = client.get("/jean.bosco/loans?x=1")
    assert res.status_code == 302 and res.headers["Location"] == "/amina.k/loans?x=1"
    assert client.post("/jean.bosco/accounts/new", data={"name": "x"}).status_code == 404


def test_not_signed_in_goes_to_the_sign_in_and_comes_back(client, person):  # noqa: F811
    res = client.get("/amina.k/goals")
    assert res.status_code == 302 and res.headers["Location"].startswith("/private/login?next=")
    client.post("/private/login", data={"email": EMAIL, "password": PASSWORD, "next": "/amina.k/goals"})
    res = enter_code(client, "/private")
    assert res.status_code == 302 and res.headers["Location"].endswith("/amina.k/goals")


@pytest.mark.parametrize("path", ["/private/", "/private/login", "/private/forgot-password"])
def test_sign_in_pages_stay_at_p(client, path):
    assert client.get(path).status_code in (200, 302)
