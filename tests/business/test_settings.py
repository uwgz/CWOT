"""Business currency: picked by the platform, confirmed (or changed) once in Settings, then locked."""
from app.extensions import db
from app.models import Business, Role
from tests.test_platform import new_business, platform_sign_in
from tests.business.test_sales import add_product, sale_data

SETTINGS = "/kigaliretail/settings/"


def confirm(client, currency="RWF", understood=True):
    data = {"currency": currency}
    if understood:
        data["understood"] = "y"
    return client.post(SETTINGS + "currency", data=data)


def test_platform_picks_the_currency(client):
    platform_sign_in(client)
    res = client.post("/altar/businesses", data=new_business(currency="KES"))
    assert res.status_code == 200 and b"to confirm in Settings" in res.data
    assert Business.query.filter_by(username="kigalifresh").one().currency == "KES"
    res = client.post("/altar/businesses", data=new_business(name="Other", username="othershop", currency="XYZ",
                                                          admin_email="o@example.com"))
    assert res.status_code == 422 and Business.query.filter_by(username="othershop").first() is None


def test_admins_are_reminded_until_the_currency_is_confirmed(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get("/kigaliretail/notes/").data
    assert b"data-currency-reminder" in page and b"Confirm your currency: RWF" in page
    assert b"Waiting for you" in client.get(SETTINGS).data


def test_confirming_needs_the_tick_and_then_locks(client, make_user, sign_in):
    user = make_user()
    sign_in()
    res = confirm(client, "USD", understood=False)
    assert res.status_code == 422 and db.session.get(Business, user.business_id).currency == "RWF"
    res = confirm(client, "USD")
    assert res.status_code == 302
    business = db.session.get(Business, user.business_id)
    assert business.currency == "USD" and business.currency_locked
    assert b"data-currency-reminder" not in client.get("/kigaliretail/notes/").data
    page = client.get(SETTINGS).data
    assert b"can't be changed any more" in page and b"Confirm currency" not in page
    res = confirm(client, "EUR")                                                   # too late
    assert db.session.get(Business, user.business_id).currency == "USD"
    assert b"already set to USD" in client.get(SETTINGS).data


def test_the_first_record_locks_the_currency(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=5)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    business = db.session.get(Business, user.business_id)
    assert business.currency_confirmed_at is None and business.currency_locked
    confirm(client, "USD")
    assert db.session.get(Business, user.business_id).currency == "RWF"


def test_only_administrators_change_the_currency(client, make_user, sign_in):
    make_user()
    make_user(username="aline.u", role=Role.MANAGER, name="Aline U")
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in(username="aline.u")
    page = client.get(SETTINGS)                         # managers open Settings for the logo and contact details …
    assert page.status_code == 200 and b"Only an administrator can confirm" in page.data
    assert confirm(client, "USD").status_code == 403    # … but not the currency
    page = client.get("/kigaliretail/dashboard/").data
    assert b"The currency isn't confirmed yet" in page and b"Open Settings" not in page



def test_staff_do_not_open_settings(client, make_user, sign_in):
    make_user()
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in(username="marie.u")
    assert client.get(SETTINGS).status_code == 403


def test_only_administrators_choose_the_business_colours(client, make_user, sign_in):
    from app.extensions import db
    from app.models import Business, Role

    admin = make_user()
    make_user(username="mgr", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    sign_in()
    colors = {"bar": "1F5135", "primary": "#14213d", "second": "#F26B1D", "third": ""}    # a code typed without the #
    client.post("/kigaliretail/settings/colors", data=colors)
    business = db.session.get(Business, admin.business_id)
    assert (business.bar_color, business.color_primary, business.color_second, business.color_third) == \
        ("#1f5135", "#14213d", "#f26b1d", None)                                            # empty = CountWell One's
    page = client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert 'id="cwColors"' in page and "--c-bar: #1f5135;" in page and "--c-brand: #14213d;" in page
    assert "--c-brand2: #f26b1d;" in page and "--c-brand3: #0d9488;" in page

    client.post("/kigaliretail/settings/colors", data=dict(colors, primary="#fff7cc"))     # too light for white text
    assert db.session.get(Business, admin.business_id).color_primary == "#14213d"
    client.post("/kigaliretail/settings/colors", data=dict(colors, second="#fff7cc"))      # fine: dark writing goes on it
    assert db.session.get(Business, admin.business_id).color_second == "#fff7cc"
    client.post("/kigaliretail/settings/colors", data={"reset": "1"})
    business = db.session.get(Business, admin.business_id)
    assert not any((business.bar_color, business.color_primary, business.color_second, business.color_third))
    assert 'id="cwColors"' not in client.get("/kigaliretail/dashboard/").get_data(as_text=True)
    assert client.post("/kigaliretail/settings/bar-color", data={"color": "#1f5135"}).status_code == 404
    client.post("/firm/logout")
    sign_in(username="mgr")
    assert client.post("/kigaliretail/settings/colors", data=colors).status_code == 403


def test_colour_helpers():
    from app.utils.colors import clean_color, contrast, css_vars, ink_on, readable

    assert clean_color("#0F6CBD") == "#0f6cbd" and clean_color("abc") == "#aabbcc"
    assert ink_on("#ffd400") == "#1f2328" and ink_on("#14213d") == "#ffffff"
    assert contrast(readable("#ffd400", "#ffffff"), "#ffffff") >= 4.5
    assert css_vars(object()) is None


def test_settings_live_at_the_business_address(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/kigaliretail/settings/").status_code == 200
    assert client.get("/kigaliretail/dashboard/settings/").status_code == 404          # the old address is gone


def test_a_shared_business_address_shows_the_business(client, make_user, sign_in):
    """WhatsApp, Telegram …: /kigaliretail shows the business's name, picture and its own text — nothing else."""
    from app.extensions import db
    from app.models import Business

    admin = make_user()
    page = client.get("/kigaliretail/login/").get_data(as_text=True)
    name = db.session.get(Business, admin.business_id).name
    assert f'<meta property="og:title" content="{name}">' in page
    assert f"Welcome to {name}." in page and "/media/share/kigaliretail.png" in page
    assert '<meta name="robots" content="noindex, nofollow">' in page
    picture = client.get("/media/share/kigaliretail.png")
    assert picture.status_code == 200 and picture.mimetype == "image/png"

    sign_in()
    client.post("/kigaliretail/settings/share", data={"share_text": "  Building   materials\nin Kigali. "})
    assert db.session.get(Business, admin.business_id).share_text == "Building materials in Kigali."
    assert client.post("/kigaliretail/settings/share", data={"share_text": "x" * 161}).status_code == 302
    assert db.session.get(Business, admin.business_id).share_text == "Building materials in Kigali."
    client.post("/firm/logout")
    assert "Building materials in Kigali." in client.get("/kigaliretail/login/").get_data(as_text=True)
    assert "og:site_name\" content=\"CountWell One\"" in client.get("/").get_data(as_text=True)      # the platform's own


def test_switched_off_businesses_have_no_preview_picture(client, make_user):
    from app.extensions import db
    from app.models import Business

    admin = make_user()
    db.session.get(Business, admin.business_id).is_active = False
    db.session.commit()
    assert client.get("/media/share/kigaliretail.png").status_code == 404
