"""The public landing page and the day / night switch on every page."""
from tests.test_platform import platform_sign_in


def test_landing_page(app, client):
    app.config["CONTACT_EMAIL"] = "hello@example.com"
    page = client.get("/").data
    assert b"Start your free month" in page and b"/pricing" in page and b"/product/sales" in page
    assert b"/contact" in page and app.config["CONTACT_EMAIL"].encode() not in page   # never written for robots
    prices = client.get("/pricing").get_data(as_text=True)                          # the real prices, on their own page
    assert f"{app.config['SUBSCRIPTION_MONTHLY_FEE']} <small>USD" in prices and "Your bill" in prices


def test_signed_in_people_skip_the_landing_page_but_can_open_it(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/").status_code == 302                 # straight to their first page
    assert b"Start your free month" in client.get("/about").data


def test_day_night_switch_everywhere(client, make_user, sign_in):
    assert b"data-theme-toggle" in client.get("/").data               # landing
    assert b"data-theme-toggle" in client.get("/firm/login").data          # sign-in pages
    assert b"data-theme-toggle" in client.get("/altar/login").data
    platform_sign_in(client)
    assert b"data-theme-toggle" in client.get("/altar/").data      # platform
    client.post("/altar/logout")
    make_user()
    sign_in()
    assert b"data-theme-toggle" in client.get("/kigaliretail/sales/").data         # inside a business


def test_shared_links_show_the_icon_and_a_short_description(client):
    import re

    page = client.get("/").get_data(as_text=True)
    image = re.search(r'<meta property="og:image" content="([^"]+)"', page).group(1)
    assert image.startswith("http") and "/static/img/share.png" in image          # absolute, as previews need
    from urllib.parse import urlparse
    assert client.get(urlparse(image).path).status_code == 200
    description = re.search(r'<meta property="og:description" content="([^"]+)"', page).group(1)
    assert len(description) <= 160 and 'og:site_name" content="CountWell One"' in page


def test_the_pictures_are_screenshots_of_the_app_and_all_exist(client):
    """Every picture on the front page is a screenshot in public/static/img/landing, and every one exists."""
    import os
    import re
    from app.site_content import PRODUCTS
    page = "".join(client.get(path).get_data(as_text=True) for path in ["/"] + [f"/product/{p['key']}" for p in PRODUCTS])
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "public")
    pictures = set(re.findall(r'src="(/static/img/landing/[\w.-]+\.webp)(?:\?v=\w+)?"', page))   # (with its version)
    assert len(pictures) >= 20
    for src in pictures:
        assert os.path.exists(root + src), src
    assert "video/" not in page                                  # no videos any more
    assert 'loading="lazy"' in page


def test_the_windows_app_has_its_page_and_its_prices(app, client):
    assert "Windows app" in client.get("/").get_data(as_text=True)                    # in the Products menu
    assert "without internet" in client.get("/product/desktop").get_data(as_text=True)
    page = client.get("/pricing").get_data(as_text=True)
    assert "Offline work" in page and f"{app.config['DESKTOP_MONTHLY_FEE']} <small>USD" in page
    assert f"{app.config['OFFLINE_MONTHLY_FEE']} <small>USD" in page and "css/landing.css" in page


def test_every_product_has_a_page_and_unknown_ones_are_not_found(client):
    from app.site_content import PRODUCTS
    for p in PRODUCTS:
        assert client.get(f"/product/{p['key']}").status_code == 200, p["key"]
    assert client.get("/product/nothing").status_code == 404


def test_stylesheets_carry_the_fingerprint_of_their_own_contents(client):
    """A changed stylesheet gets a new address, so no browser keeps showing an old one (they keep /static for a year)."""
    import hashlib
    import os
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "public", "static")
    with open(os.path.join(root, "css", "landing.css"), "rb") as f:
        version = hashlib.sha1(f.read()).hexdigest()[:10]
    assert f"/static/css/landing.css?v={version}" in client.get("/").get_data(as_text=True)


def test_whatsapp_is_on_the_contact_page_not_floating(app, client, monkeypatch):
    assert 'href="https://wa.me/' not in client.get("/contact").get_data(as_text=True)   # no phone set: no WhatsApp link
    monkeypatch.setitem(app.config, "CONTACT_PHONE", "+250 788 000 000")
    assert 'href="https://wa.me/250788000000"' in client.get("/contact").get_data(as_text=True)
    assert 'class="lp-wa"' not in client.get("/").get_data(as_text=True)      # Flora is where the floating button was


def test_manufacturing_is_on_the_front_page_with_its_own_page(client):
    """Manufacturing (Settings → Manufacturing) has a slide on the front page, a card, and its own page with pictures."""
    page = client.get("/").get_data(as_text=True)
    assert "/product/manufacture" in page and "Make what you sell" in page and "d-manufacture.webp" in page
    product = client.get("/product/manufacture").get_data(as_text=True)
    assert "d-make.webp" in product and "p-manufacture.webp" in product and "Five short steps" in product


def test_social_media_in_the_footer_only_the_pages_that_are_set(app, client):
    page = client.get("/").get_data(as_text=True)
    assert 'href="https://facebook.com/example"' in page and 'aria-label="Facebook"' in page      # set in TestingConfig
    assert 'aria-label="Instagram"' not in page                                                    # not set: not shown
    app.config["CONTACT_PHONE"] = "+250 788 000 000"
    assert 'href="https://wa.me/250788000000"' in client.get("/pricing").get_data(as_text=True)


def test_trusted_by_shows_real_numbers_and_only_businesses_that_agreed(client, make_user, sign_in):
    """Above the footer: numbers counted from the database, and a business's name only once the platform ticks it."""
    from app.extensions import db
    from app.models import Business

    assert "site-stats" not in client.get("/").get_data(as_text=True)          # no business yet: nothing to show
    make_user()
    business = Business.query.one()
    business.country = "RW"
    db.session.commit()
    page = client.get("/").get_data(as_text=True)
    assert "site-stats" in page and "Records this month" in page and "Rwanda" in page
    assert business.name not in page.split("site-stats")[1]                   # not shown without its OK
    platform_sign_in(client)
    assert client.post(f"/altar/businesses/{business.username}/on-site", data={"on": "1"}).status_code == 302
    assert Business.query.one().on_site is True
    client.post("/altar/logout")
    assert business.name in client.get("/pricing").get_data(as_text=True).split("site-stats")[1]


def test_the_phone_menu_starts_with_sign_in_and_the_language(client):
    """Small screens: the header keeps day/night and the menu; the menu opens with Sign in and the language side by
    side, a line, then the products; its button turns into an X while it is open."""
    page = client.get("/").get_data(as_text=True)
    menu = page[page.index('data-burger-menu'):]
    top, rest = menu.split('<hr class="site-mobile-line">', 1)
    assert "Sign in" in top and "data-lang-menu" in top and "Pricing" in rest
    assert 'class="site-burger-close"' in page and "site-wide-only" in page


def test_pictures_with_a_night_version_show_it_in_dark_mode(client):
    """Every <name>-dark.webp is listed in DARK_PICTURES (and nothing else is), and the page offers both pictures."""
    from pathlib import Path

    from app.routes.site import DARK_PICTURES

    folder = Path(__file__).resolve().parents[1] / "public" / "static" / "img" / "landing"
    assert DARK_PICTURES == {p.stem[:-len("-dark")] for p in folder.glob("*-dark.webp")}
    page = client.get("/").get_data(as_text=True)
    assert 'class="pic-day" src="/static/img/landing/d-sales.webp' in page
    assert 'class="pic-night" src="/static/img/landing/d-sales-dark.webp' in page


def test_the_windows_app_is_shown_on_a_windows_desktop(client):
    page = client.get("/product/desktop").get_data(as_text=True)
    assert 'class="lp-desk"' in page and 'class="lp-desk-bar"' in page and "d-offline.webp" in page


def test_sign_up_says_how_to_get_an_account(client):
    """"Sign up" on the sign-in pages and the site: CountWell One creates every account, so the page says how to ask
    (Contact page, WhatsApp, Flora) and what happens next."""
    for path, kind in (("/private/login", "personal"), ("/firm/login", None)):
        page = client.get(path).get_data(as_text=True)
        assert "Sign up" in page and "/signup" in page, path
    page = client.get("/signup?for=personal").get_data(as_text=True)
    assert "Sign up for CountWell One" in page and "within 24 hours" in page
    assert "/contact?about=start" in page and "/contact?about=personal" in page and 'data-open-assistant="account"' in page
    assert 'su-card su-on" id="personal"' in page
    home = client.get("/").get_data(as_text=True)
    assert 'href="/signup"' in home
