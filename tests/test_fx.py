"""Exchange rates for CountWell Personal (app/utils/fx.py): saved once a day, used by every page, and a rate that
jumps too far in a day is not believed."""
from app.extensions import db
from app.models import FxRate
from app.utils import currency, fx
from tests.personal.test_pages import person, signed_in  # noqa: F401  (fixtures)


def test_todays_rates_are_saved_and_used(app):
    with app.app_context():
        before = dict(currency.RATES)
        try:
            n = fx.refresh(app, fetched={"RWF": 1050.0, "USD": 0.72, "EUR": 0.63})
            assert n >= 3 and db.session.get(FxRate, "RWF").per_cad == 1050.0
            assert currency.RATES["RWF"] == 1050.0 and currency.RATES["CAD"] == 1.0
            assert currency.convert(1, "CAD", "RWF") == 1050.0
            # a broken answer (the franc ten times weaker overnight) is not believed: yesterday's stays
            fx.refresh(app, fetched={"RWF": 10500.0})
            assert db.session.get(FxRate, "RWF").per_cad == 1050.0 and currency.RATES["RWF"] == 1050.0
            assert "XYZ" not in currency.RATES                      # only the currencies people can choose
        finally:
            currency.RATES.clear()
            currency.RATES.update(before)


def test_no_internet_keeps_the_rates(app):
    with app.app_context():
        assert fx.refresh(app) == 0                                 # (tests never go online)


def test_people_see_the_rates_of_their_own_currencies_and_can_report_one(app, client, person, signed_in):  # noqa: F811
    """Settings, the Dashboard and Accounts show the rates the totals use — only for the person's own currencies —
    with a link that tells the CountWell One team when one looks wrong."""
    from app.extensions import db
    from app.models import PersonalAccount
    from app.models.personal.finance import AccountType

    db.session.add(PersonalAccount(user_id=person.id, name="Dollars", type=AccountType.SAVINGS, currency="USD",
                                   opening=10, last_four="123456781234"))
    db.session.commit()
    at = signed_in
    for page in ("/private/settings", "/private/dashboard", "/private/accounts"):
        html = client.get(at(page)).get_data(as_text=True)
        assert "Exchange rates used" in html and "1 USD = " in html, page
        assert "1 EUR = " not in html                                  # not one of this person's currencies
        assert "/contact?about=help&amp;text=Suspicious+exchange+rate" in html         # never our email address


def test_the_platform_sees_when_the_rates_were_updated_and_can_update_them(client, app):
    """Platform → Settings: when the rates were last fetched (or that the built-in ones are in use), and a button."""
    from app.utils import fx
    from tests.test_platform import platform_sign_in

    platform_sign_in(client)
    page = client.get("/altar/settings").get_data(as_text=True)
    assert "Exchange rates" in page and "Update exchange rates now" in page
    res = client.post("/altar/settings/rates", follow_redirects=True)                  # (no internet in tests)
    assert res.status_code == 200
    before, as_of = dict(currency.RATES), fx.as_of
    try:
        fx.refresh(app, fetched={"RWF": 1033.55, "USD": 0.72})
        assert "Last updated" in client.get("/altar/settings").get_data(as_text=True)
    finally:
        currency.RATES.clear()
        currency.RATES.update(before)
        fx.as_of = as_of


def test_a_new_server_reads_the_saved_rates_at_its_first_page(app, monkeypatch):
    """A server that has just started (its clock near zero) must not keep the built-in rates for five minutes: every
    page would then show other totals than the pages of the servers that have read today's rates."""
    import time

    before, as_of, loaded = dict(currency.RATES), fx.as_of, fx._loaded_at
    try:
        fx.refresh(app, fetched={"RWF": 1066.39, "USD": 0.72})
        currency.RATES["RWF"] = 1033.55                             # a new server: the built-in rate, nothing read yet
        fx._loaded_at, fx.as_of = None, None
        monkeypatch.setattr(time, "monotonic", lambda: 12.0)        # started 12 seconds ago
        fx.load()
        assert currency.RATES["RWF"] == 1066.39 and fx.as_of is not None
    finally:
        currency.RATES.clear()
        currency.RATES.update(before)
        fx.as_of, fx._loaded_at = as_of, loaded


def test_a_rate_is_one_line_the_way_people_say_it():
    assert currency.rate(1066.3912) == "1,066.39" and currency.rate(1.37125) == "1.3713" and currency.rate(1.5) == "1.5"
    assert currency.rate(0.000937743) == "0.000937743"
