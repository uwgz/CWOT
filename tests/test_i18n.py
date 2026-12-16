"""Languages (app/utils/i18n.py): English by default and inside; French on the pages (the only other language)."""
import json
import os
import re
from datetime import date

from app.utils import i18n
from tests.personal.test_pages import person, signed_in  # noqa: F401  (fixtures)
from tests.business.test_sales import add_product

HERE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "translations")


def catalog(code):
    return json.load(open(os.path.join(HERE, f"{code}.json"), encoding="utf-8"))


def test_only_english_and_french():
    assert set(i18n.LANGUAGES) == {"en", "fr"}
    assert not os.path.exists(os.path.join(HERE, "rw.json")) and not os.path.exists(os.path.join(HERE, "sw.json"))


def test_catalog_is_complete():
    fr = catalog("fr")
    assert len(fr) > 500
    for key in fr:
        names = set(re.findall(r"\{(\w+)\}", key))
        assert fr[key].strip(), key
        assert set(re.findall(r"\{(\w+)\}", fr[key])) == names, key   # same {placeholders}


def test_translate_words_patterns_and_dates(app):
    with app.test_request_context():
        from flask import g

        g.lang = "fr"
        assert i18n._("New order") == "Nouvelle commande"
        assert i18n._("46 orders this month") == "46 commandes ce mois-ci"                  # a pattern
        assert i18n._("November 2026") == "novembre 2026"
        assert i18n._("Something nobody translated") == "Something nobody translated"      # stays English
        assert i18n.short_date(date(2026, 11, 14)) == "14 nov. 2026"
        g.lang = "en"
        assert i18n._("New order") == "New order" and i18n.short_date(date(2026, 11, 14)) == "Nov 14, 2026"


def test_template_text_is_translated_but_not_scripts_or_data(app):
    from flask import g, render_template_string

    with app.test_request_context():
        g.lang = "fr"
        html = render_template_string('<h1>New order</h1><input placeholder="Search orders"><p>{{ name }}</p>'
                                      '<script>var t = "New order";</script>', name="New order")
        assert "<h1>Nouvelle commande</h1>" in html and 'placeholder="Rechercher des commandes"' in html
        assert "<p>New order</p>" in html                        # a customer or product called that stays as typed
        assert 'var t = "New order";' in html


def test_english_by_default_and_the_switcher_remembers_it_on_the_device(client, make_user, sign_in):
    user = make_user()
    sign_in()
    add_product(user, qty=5)
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert 'lang="en"' in page and "Create order" in page and "data-lang-menu" in page

    res = client.post("/language", data={"lang": "fr", "next": "/kigaliretail/sales/"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/kigaliretail/sales/")
    cookie = res.headers["Set-Cookie"]
    assert cookie.startswith("lang=fr") and "Max-Age=31536000" in cookie                  # kept a year, on this device
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert 'lang="fr"' in page and "Créer une commande" in page and "Tableau de bord" in page

    client.post("/language", data={"lang": "xx"})                                          # unknown: ignored
    assert "Créer une commande" in client.get("/kigaliretail/sales/").get_data(as_text=True)
    client.post("/language", data={"lang": "rw"})                                          # no longer offered: ignored
    assert "Créer une commande" in client.get("/kigaliretail/sales/").get_data(as_text=True)
    res = client.post("/language", data={"lang": "en", "next": "https://evil.example/"})   # only our own pages
    assert res.headers["Location"].endswith("/") and "evil" not in res.headers["Location"]
    for sneaky in ("/\\evil.example", "//evil.example", "/\t/evil.example"):            # read as other sites by browsers
        assert "evil" not in client.post("/language", data={"lang": "en", "next": sneaky}).headers["Location"]
    assert "Create order" in client.get("/kigaliretail/sales/").get_data(as_text=True)


def test_the_language_stays_through_signing_out_and_in(client, make_user, sign_in):
    make_user()
    client.post("/language", data={"lang": "fr", "next": "/firm/login"})                      # chosen before signing in
    assert "Connectez-vous à votre entreprise" in client.get("/firm/login").get_data(as_text=True)
    sign_in()                                                                               # a fresh session …
    assert "Créer une commande" in client.get("/kigaliretail/sales/").get_data(as_text=True)    # … same language
    client.post("/firm/logout")
    assert "Connectez-vous à votre entreprise" in client.get("/firm/login").get_data(as_text=True)  # signed out: still French


def test_personal_pages_follow_the_device_too(client, signed_in, person):  # noqa: F811
    client.post("/language", data={"lang": "fr"})
    assert 'lang="fr"' in client.get(signed_in("/private/transactions")).get_data(as_text=True)


def test_the_rest_of_the_pages_are_translated_too(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post("/language", data={"lang": "fr"})
    notes = client.get("/kigaliretail/notes/").get_data(as_text=True)
    assert "Connexion et accès" in notes and "Arbres de formules" in notes                   # the Notes guide
    assert "Ajouter un membre" in client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert "Nouveau sondage" in client.get("/kigaliretail/surveys/").get_data(as_text=True)
    assert "Envoyer un document" in client.get("/kigaliretail/documents/").get_data(as_text=True)


def test_personal_loans_in_french(client, signed_in, person):  # noqa: F811
    client.post("/language", data={"lang": "fr"})
    page = client.get(signed_in("/private/loans"), follow_redirects=True).get_data(as_text=True)
    assert "L'argent que vous avez prêté et celui que vous avez emprunté" in page.replace("&#39;", "'")   # its subtitle


def test_subscription_labels_and_patterns(app):
    from app.utils import i18n

    for text, lang, want in (("Paid until Feb 2027", "fr", "Payé jusqu'à févr. 2027"),
                             ("Survey ready. Copy the link and share it.", "fr", "Sondage prêt. Copiez le lien et partagez-le.")):
        assert i18n.translate(text, lang=lang) == want
    assert i18n.translate("Goal saved.", lang="fr") == "Objectif enregistré."            # exact text beats any pattern


def test_every_catalog_loads_even_with_a_value_used_twice():
    """A key like "Enter how much {x} should receive, in {x}." must not stop pages in that language."""
    from app.utils import i18n

    i18n.reload()
    assert i18n._load("fr")
    key, value = i18n._number_repeats("Pay {x} to {x}.", "Payer {x} à {x}.")
    assert key == "Pay {x} to {x__2}." and value == "Payer {x} à {x__2}."
