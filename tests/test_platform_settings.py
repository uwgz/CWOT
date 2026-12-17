"""Platform → Settings: contact details, prices and social media, changed on the platform instead of in .env
(app/utils/platform_settings.py)."""
from app.extensions import db
from app.models import PlatformSetting
from app.utils import platform_settings
from tests.test_platform import platform_sign_in

FORM = {"CONTACT_EMAIL": "countwell@example.com", "CONTACT_PHONE": "+250 788 888 888", "CONTACT_ADDRESS": "KG 11 Ave, Kigali",
        "CONTACT_HOURS": "Monday to Saturday, 8:00 to 18:00", "SUBSCRIPTION_CURRENCY": "USD",
        "SUBSCRIPTION_MONTHLY_FEE": "9.99", "PERSONAL_SUBSCRIPTION_MONTHLY_FEE": "4.99", "DESKTOP_MONTHLY_FEE": "4.99",
        "OFFLINE_MONTHLY_FEE": "2.99", "BRANCH_MONTHLY_FEE": "", "SOCIAL_FACEBOOK": "https://facebook.com/countwellone",
        "SOCIAL_INSTAGRAM": "", "SOCIAL_X": "", "SOCIAL_LINKEDIN": "", "SOCIAL_YOUTUBE": "", "SOCIAL_TIKTOK": ""}


RWF_PRICES = {"SUBSCRIPTION_CURRENCY": "RWF", "SUBSCRIPTION_MONTHLY_FEE": "10000", "PERSONAL_SUBSCRIPTION_MONTHLY_FEE": "5000",
              "DESKTOP_MONTHLY_FEE": "5000", "OFFLINE_MONTHLY_FEE": "3000", "BRANCH_MONTHLY_FEE": ""}


def test_only_the_platform_administrator_sees_them(client):
    assert client.get("/altar/settings").status_code == 302
    platform_sign_in(client)
    page = client.get("/altar/settings").get_data(as_text=True)
    assert "Contact" in page and "Prices" in page and "Social media" in page


def test_saved_settings_are_used_everywhere(app, client):
    platform_sign_in(client)
    res = client.post("/altar/settings", data=FORM)
    assert res.status_code == 302 and db.session.get(PlatformSetting, "CONTACT_PHONE").value == "+250 788 888 888"
    contact = client.get("/contact").get_data(as_text=True)
    assert "+250 788 888 888" in contact and "KG 11 Ave, Kigali" in contact and "Monday to Saturday" in contact
    assert "countwell@example.com" not in contact                               # the email is never shown
    assert "9.99 <small>USD" in client.get("/pricing").get_data(as_text=True)
    assert "https://facebook.com/countwellone" in client.get("/").get_data(as_text=True)


def test_wrong_values_are_refused_and_nothing_is_saved(client):
    platform_sign_in(client)
    res = client.post("/altar/settings", data=dict(FORM, CONTACT_EMAIL="not-an-email", SOCIAL_X="x.com/me",
                                                   SUBSCRIPTION_MONTHLY_FEE="-3", CONTACT_PHONE="call me"))
    page = res.get_data(as_text=True)
    assert res.status_code == 422 and "Enter a valid email address" in page and "starting with https://" in page
    assert "below zero" in page and "country code" in page and PlatformSetting.query.count() == 0


def test_the_currency_can_change_whenever_even_with_payments(app, client, monkeypatch):
    platform_sign_in(client)
    monkeypatch.setattr(platform_settings, "payments_recorded", lambda: True)
    assert client.post("/altar/settings", data=FORM).status_code == 302
    page = client.get("/altar/settings").get_data(as_text=True)
    assert 'data-currency-now="USD"' in page and 'data-payments="1"' in page and "disabled" not in page.split("data-currency>")[0][-200:]
    # the prices must be written in the new currency: 4.99 can't be RWF (no decimals), and nothing is saved
    res = client.post("/altar/settings", data=dict(FORM, SUBSCRIPTION_CURRENCY="RWF", SUBSCRIPTION_MONTHLY_FEE="10000"))
    assert res.status_code == 422 and "RWF amounts have no decimals" in res.get_data(as_text=True)
    assert app.config["SUBSCRIPTION_CURRENCY"] == "USD"
    res = client.post("/altar/settings", data=dict(FORM, **RWF_PRICES))
    assert res.status_code == 302 and app.config["SUBSCRIPTION_CURRENCY"] == "RWF"


def test_empty_stays_empty(app, client):
    platform_sign_in(client)
    client.post("/altar/settings", data=FORM)
    assert app.config["CONTACT_PHONE"] == "+250 788 888 888"
    client.post("/altar/settings", data=dict(FORM, CONTACT_PHONE="", SOCIAL_FACEBOOK=""))
    assert app.config["CONTACT_PHONE"] == "" and db.session.get(PlatformSetting, "CONTACT_PHONE").value == ""
    page = client.get("/contact").get_data(as_text=True)
    assert "+250 788 888 888" not in page and "facebook.com/countwellone" not in client.get("/").get_data(as_text=True)


def test_a_price_left_empty_is_ask_us_and_nothing_is_charged(app, client):
    from app.routes.platform.subscriptions import default_fee

    platform_sign_in(client)
    client.post("/altar/settings", data=dict(FORM, DESKTOP_MONTHLY_FEE="", SUBSCRIPTION_MONTHLY_FEE=""))
    pricing = client.get("/pricing").get_data(as_text=True)
    assert "4.99 <small>USD" in pricing and "ask us" in pricing and "None" not in pricing
    answer = client.post("/chat", json={"question": "How much does it cost?"}).get_json()["answer"]
    assert "ask us" in answer and "None" not in answer
    with app.test_request_context():
        assert default_fee() == 0                                             # nothing charged for what has no price
    platform_page = client.get("/altar/settings").get_data(as_text=True)
    assert "Prices are not set" in platform_page and "CountWell Business, a month" in platform_page


def test_they_are_never_read_from_env(monkeypatch):
    """config.py writes the defaults; nothing in it reads these from the environment."""
    import config

    monkeypatch.setenv("CONTACT_PHONE", "+1 555 0100")
    monkeypatch.setenv("SUBSCRIPTION_MONTHLY_FEE", "999")
    source = open(config.__file__, encoding="utf-8").read()
    for s in platform_settings.SETTINGS:
        assert f'environ.get("{s.key}"' not in source, s.key


def test_messages_arrive_where_the_platform_says(app, client):
    platform_sign_in(client)
    client.post("/altar/settings", data=dict(FORM, CONTACT_EMAIL="inbox@example.com"))
    client.post("/chat", json={"question": "Do you integrate with QuickBooks?"})
    assert app.extensions["mail_outbox"][-1]["to"] == "inbox@example.com"
    assert "inbox@example.com" not in client.get("/contact").get_data(as_text=True)


def test_an_empty_currency_can_be_set_even_with_payments(app, client, monkeypatch):
    platform_sign_in(client)
    monkeypatch.setattr(platform_settings, "payments_recorded", lambda: True)
    app.config["SUBSCRIPTION_CURRENCY"] = ""
    page = client.get("/altar/settings").get_data(as_text=True)
    assert 'name="SUBSCRIPTION_CURRENCY" class="input" data-currency>' in page
    assert client.post("/altar/settings", data=FORM).status_code == 302 and app.config["SUBSCRIPTION_CURRENCY"] == "USD"
    assert client.post("/altar/settings", data=dict(FORM, SUBSCRIPTION_CURRENCY="EUR")).status_code == 302
    assert app.config["SUBSCRIPTION_CURRENCY"] == "EUR"


def test_each_payment_keeps_its_currency_when_the_prices_change(app, client):
    """The payments recorded before a change stay in the currency they were received in; the prices remembered for
    each person are cleared (they were in the old currency); a person sees every amount with its currency."""
    from app.models import PersonalSubscriptionPayment, PersonalUser
    from app.routes.personal.settings.services import billing_info as billing

    platform_sign_in(client)
    client.post("/altar/settings", data=FORM)                                  # USD
    user = PersonalUser(name="Jean Habimana", email="jean@example.com", monthly_fee=499)
    user.set_password("Jean-Test-12345")
    db.session.add(user)
    db.session.flush()
    old = PersonalSubscriptionPayment(personal_user_id=user.id, start_month="2026-01", months=1, amount=999, currency="USD")
    db.session.add(old)
    db.session.commit()
    with app.test_request_context():
        assert "9.99 USD" in [i["amount"] for i in billing(user)["invoices"]]

    res = client.post("/altar/settings", data=dict(FORM, **RWF_PRICES))
    assert res.status_code == 302 and app.config["SUBSCRIPTION_CURRENCY"] == "RWF"
    db.session.expire_all()
    assert db.session.get(PersonalSubscriptionPayment, old.id).currency == "USD"
    assert db.session.get(PersonalUser, user.id).monthly_fee is None           # pays the new price
    with app.test_request_context():
        b = billing(db.session.get(PersonalUser, user.id))
        assert "9.99 USD" in [i["amount"] for i in b["invoices"]] and b["fee"] == "5,000 RWF a month"
    page = client.get("/altar/subscriptions").get_data(as_text=True)
    assert "9.99</b>" in page and '<small class="text-faint">USD</small>' in page


def _person(name="Jean Habimana", email="jean@example.com"):
    from app.models import PersonalUser

    user = PersonalUser(name=name, email=email)
    user.set_password("Jean-Test-12345")
    db.session.add(user)
    db.session.commit()
    return user


def _pay(client, user, **overrides):
    from datetime import date

    from app.models.subscription import add_months, month_key

    data = {"business": f"p{user.id}", "months": "1", "start_month": add_months(month_key(date.today()), 1), "amount": "4.99",
            "paid_on": date.today().isoformat(), "method": "Cash", "note": "", "back": "personal", "currency": "USD"}
    data.update(overrides)
    return client.post("/altar/subscriptions/pay", data=data)


def test_a_payment_keeps_the_currency_it_was_received_in(app, client):
    from app.models import PersonalSubscriptionPayment

    platform_sign_in(client)
    assert _pay(client, _person()).status_code == 302
    p = PersonalSubscriptionPayment.query.one()
    assert (p.amount, p.currency) == (499, "USD")


def test_no_payment_without_a_currency(app, client):
    """With no currency the amount can't be read (9.99, or 999?): recording is refused."""
    from app.models import PersonalSubscriptionPayment

    platform_sign_in(client)
    user = _person()
    app.config["SUBSCRIPTION_CURRENCY"] = ""
    res = _pay(client, user, currency="", amount="999")
    assert res.status_code == 422 and "Set the currency of the prices first" in res.get_data(as_text=True)
    assert PersonalSubscriptionPayment.query.count() == 0


def test_no_payment_when_the_currency_changed_while_the_form_was_open(app, client):
    """The form was shown in USD, then the currency became RWF: "4.99" would be read as RWF. Refused."""
    from app.models import PersonalSubscriptionPayment

    platform_sign_in(client)
    user = _person()
    res = _pay(client, user, currency="EUR")                                  # the form said EUR; the prices are USD now
    assert res.status_code == 422 and "changed to USD while this was open" in res.get_data(as_text=True)
    assert PersonalSubscriptionPayment.query.count() == 0


def test_no_business_and_no_personal_account_before_their_price_is_set(app, client):
    """Everyone pays: with the price (or its currency) not set, nothing can be created — on the platform or anywhere."""
    from app.models import Business, PersonalUser
    from app.routes.platform.personal.accounts import PersonalError, create_account

    platform_sign_in(client)
    client.post("/altar/settings", data=dict(FORM, SUBSCRIPTION_MONTHLY_FEE="", PERSONAL_SUBSCRIPTION_MONTHLY_FEE=""))
    page = client.get("/altar/").get_data(as_text=True)
    assert "Set the price first" in page and 'data-open-modal="businessModal"' not in page
    res = client.post("/altar/businesses", data={"name": "One Transport LTD", "username": "onetransport",
                                                 "admin_name": "Jean Habimana", "admin_email": "jean@example.com",
                                                 "currency": "RWF"})
    assert res.status_code == 302 and Business.query.filter_by(username="onetransport").first() is None
    try:
        Business.create("One Transport LTD")
        raise AssertionError("created without a price")
    except ValueError as e:
        assert "Platform → Settings" in str(e)
    try:
        create_account("Jean Habimana", "jean@example.com", "RWF")
        raise AssertionError("created without a price")
    except PersonalError:
        pass
    assert PersonalUser.query.filter_by(email="jean@example.com").first() is None
    assert "Set the price first" in client.get("/altar/personal").get_data(as_text=True)

    client.post("/altar/settings", data=FORM)                                 # prices set: both work again
    assert Business.create("One Transport LTD").username == "onetransportltd"
    with app.test_request_context():                                          # (its set-password link is a web address)
        assert create_account("Jean Habimana", "jean@example.com", "RWF")[0].email == "jean@example.com"


def test_a_price_is_never_zero(client):
    platform_sign_in(client)
    for key in ("SUBSCRIPTION_MONTHLY_FEE", "PERSONAL_SUBSCRIPTION_MONTHLY_FEE", "DESKTOP_MONTHLY_FEE", "OFFLINE_MONTHLY_FEE"):
        res = client.post("/altar/settings", data=dict(FORM, **{key: "0"}))
        assert res.status_code == 422 and "zero" in res.get_data(as_text=True), key


def test_each_part_has_its_own_save_and_the_others_stay(app, client):
    platform_sign_in(client)
    client.post("/altar/settings", data=FORM)
    page = client.get("/altar/settings").get_data(as_text=True)
    assert page.count('action="/altar/settings#') == len(platform_settings.GROUPS)        # one pop-up form per part
    assert page.count('data-open-modal="settings-') == len(platform_settings.GROUPS)       # each opened by its Change
    assert "+250 788 888 888</dd>" in page.replace("\n", "").replace("  ", "")             # what is saved, shown
    social = {k: v for k, v in FORM.items() if k.startswith("SOCIAL_")}
    res = client.post("/altar/settings", data=dict(social, SOCIAL_INSTAGRAM="https://instagram.com/countwellone"))
    assert res.status_code == 302
    assert db.session.get(PlatformSetting, "SOCIAL_INSTAGRAM").value == "https://instagram.com/countwellone"
    assert db.session.get(PlatformSetting, "CONTACT_PHONE").value == "+250 788 888 888"      # Contact untouched
    assert db.session.get(PlatformSetting, "SUBSCRIPTION_MONTHLY_FEE").value == "9.99"       # Prices untouched
    res = client.post("/altar/settings", data={"CONTACT_EMAIL": "not-an-email"})            # a problem in one part
    page = res.get_data(as_text=True)
    assert res.status_code == 422 and "+250 788 888 888" in page and "instagram.com/countwellone" in page
    res = client.post("/altar/settings", data={"group": "contact", "CONTACT_EMAIL": "not-an-email"})
    page = res.get_data(as_text=True)
    assert 'id="settings-contact" data-autofocus' in page                                   # its pop-up opens again


def test_the_administrator_sets_their_name_in_contact(app, client):
    from app.models import PlatformAdmin

    platform_sign_in(client)
    page = client.get("/altar/settings").get_data(as_text=True)
    assert "Your name" in page and "Not set: your username is shown" in page
    contact = {k: v for k, v in FORM.items() if k.startswith("CONTACT_")}
    assert client.post("/altar/settings", data=dict(contact, group="contact", full_name="Jean  Habimana")).status_code == 302
    assert PlatformAdmin.query.one().full_name == "Jean Habimana"
    assert "Jean Habimana" in client.get("/altar/").get_data(as_text=True)            # top right
    client.post("/altar/settings", data=dict(contact, group="contact", full_name=""))  # empty: the username again
    assert PlatformAdmin.query.one().full_name == "Platform administrator"
