"""The shared "ask first" pieces of _ui.html: asks_first (the question on any form or button) and
delete_with_confirmation (a whole delete form). Every page that deletes or changes something risky uses them."""
from flask import g, render_template_string

PIECES = '{% from "_ui.html" import asks_first, delete_with_confirmation %}'


def render(app, source, lang="en", **values):
    with app.test_request_context():
        g.lang = lang
        return render_template_string(PIECES + source, **values)


def test_asks_first_writes_the_question_the_pop_up_shows(app):
    html = render(app, '<form {{ asks_first("Delete this quote?", "Delete", explain="It won\'t be the quote of the day any more.", danger=true) }}>')
    assert 'data-confirm="Delete this quote?"' in html and 'data-confirm-ok="Delete"' in html
    assert 'data-confirm-text="It won&#39;t be the quote of the day any more."' in html     # (the browser shows: won't)
    assert 'data-confirm-tone="danger"' in html
    calm = render(app, '<form {{ asks_first("Give this code?", "Give code") }}>')
    assert "data-confirm-tone" not in calm and "data-confirm-text" not in calm


def test_names_are_escaped_once(app):
    html = render(app, '<form {{ asks_first("Delete " ~ name ~ "?", "Delete") }}>', name='Rice & "Co" <b>')
    assert 'data-confirm="Delete Rice &amp; &#34;Co&#34; &lt;b&gt;?"' in html
    made = render(app, '<form {{ asks_first(_m("Delete {no}?", no=name), "Delete") }}>', name="One Transport & Co")
    assert 'data-confirm="Delete One Transport &amp; Co?"' in made                         # not &amp;amp;


def test_the_words_follow_the_page_language(app):
    html = render(app, '{{ delete_with_confirmation("/x", "Delete this quote?", explain="It won\'t be the quote of the day any more.", '
                       'name="Delete this quote", tip="Delete") }}', lang="fr")
    assert 'data-confirm="Supprimer cette citation ?"' in html and 'data-confirm-ok="Supprimer"' in html
    assert "Ce ne sera plus la citation du jour." in html


def test_delete_with_confirmation_is_a_whole_form(app):
    html = render(app, '{{ delete_with_confirmation("/kigaliretail/stock/locations/delete", "Remove Shelf A?", ok="Remove", '
                       'name="Remove Shelf A", hidden={"location_id": 7}, button_class="icon-btn hover:text-bad") }}')
    assert '<form method="post" action="/kigaliretail/stock/locations/delete" class="contents"' in html
    assert 'name="csrf_token"' in html and '<input type="hidden" name="location_id" value="7">' in html
    assert 'data-confirm-tone="danger"' in html and 'data-confirm-ok="Remove"' in html
    assert 'class="icon-btn hover:text-bad" aria-label="Remove Shelf A"' in html and html.count("<button") == 1
    labelled = render(app, '{{ delete_with_confirmation("/s", "Delete Staff survey?", label="Delete survey", form_class="ml-auto") }}')
    assert 'class="ml-auto"' in labelled and "Delete survey</button>" in labelled
    bare = render(app, '{{ delete_with_confirmation("/d", "Delete?", form_class=none) }}')
    assert 'action="/d" data-confirm' in bare                                               # no class at all


def test_pages_ask_through_the_shared_pieces(client, make_user, sign_in):
    """A real page: the product the business can delete asks first, in red, with its own words."""
    from tests.business.test_sales import add_product

    user = make_user()
    sign_in()
    add_product(user, name="Cement 50kg")
    page = client.get("/kigaliretail/stock/").data.decode()
    assert 'data-confirm="Delete Cement 50kg?"' in page and 'data-confirm-tone="danger"' in page
