"""Quote of the day: only the quotes a business (Notes) or a person (Journal) adds; none are built into the app.
Shown on the page, under the business's emails, and sent every day by email + notification."""
from datetime import date, timedelta

from app.extensions import db
from app.models import Business, Notification, Quote, Role
from app.routes.business.notifications.services import daily_quote_alerts
from app.utils import quotes
from tests.personal.test_pages import person, signed_in  # noqa: F401  (fixtures)

DAY = date(2026, 11, 15)
EVEN = DAY


def add_quotes(business_id, *texts):
    db.session.add_all([Quote(text=t, author="Our founder", business_id=business_id) for t in texts])
    db.session.commit()


def test_no_quotes_no_quote_of_the_day(app, client, make_user, sign_in):
    admin = make_user()
    assert quotes.for_business(admin.business_id, DAY) is None
    assert daily_quote_alerts(DAY) == 0
    sign_in()
    page = client.get("/kigaliretail/notes/").get_data(as_text=True)
    assert "Quote of the day" not in page and "Add quote" in page


def test_one_of_your_quotes_a_day_and_every_one_comes_round(app, make_user):
    admin = make_user()
    texts = [f"Quote {n}" for n in range(5)]
    add_quotes(admin.business_id, *texts)
    assert quotes.for_business(admin.business_id, DAY) == quotes.for_business(admin.business_id, DAY)
    seen = {quotes.for_business(admin.business_id, DAY + timedelta(days=n))["text"] for n in range(5)}
    assert seen == set(texts)


def test_everyone_in_every_business_with_quotes_gets_it_once_a_day(app, make_user):
    jody = make_user()
    make_user(username="sam", role=Role.STAFF)
    make_user(username="nomail", role=Role.STAFF, email=None)
    eric = make_user(business="Huye Shop", username="eric")
    make_user(business="No Quotes", username="ann")
    olga = make_user(business="Closed Shop", username="olga")
    Business.find("closedshop").is_active = False                 # switched off: nothing
    add_quotes(jody.business_id, "Serve every customer well.")
    add_quotes(eric.business_id, "Count every coin.")
    add_quotes(olga.business_id, "Closed.")
    outbox = app.extensions.setdefault("mail_outbox", [])
    outbox.clear()

    assert daily_quote_alerts(DAY) == 4                          # jody, sam, nomail (notification only), eric
    db.session.commit()
    notes = Notification.query.filter_by(key=f"quote:{DAY.isoformat()}").all()
    assert len(notes) == 4 and {n.kind for n in notes} == {"quote"} and notes[0].link.endswith("/notes/")
    mails = [m for m in outbox if "Quote of the day" in m["subject"]]
    assert sorted(m["to"] for m in mails) == ["eric@example.com", "jody.d@example.com", "sam@example.com"]
    mine = next(m for m in mails if m["to"] == "sam@example.com")
    assert mine["text"].count("Serve every customer well.") == 1                       # not again at the foot
    assert daily_quote_alerts(DAY) == 0                          # twice the same day: nothing more


def test_the_businesss_emails_carry_its_quote_at_the_foot(app, make_user):
    from app.routes.business.notifications.services import notify
    from app.utils.mail import render_email

    with app.app_context():
        html, text = render_email(title="Hello")
    assert "“" not in text                                       # no quotes: nothing at the foot
    jody = make_user()
    add_quotes(jody.business_id, "Serve every customer well.")
    outbox = app.extensions.setdefault("mail_outbox", [])
    outbox.clear()
    notify(jody.business_id, [jody], kind="info", key="x", title="Hello", email={})
    assert "Serve every customer well." in outbox[-1]["text"]


def test_managers_add_quotes_that_take_turns(client, make_user, sign_in):

    make_user()
    make_user(username="sam", role=Role.STAFF)
    sign_in()
    res = client.post("/kigaliretail/notes/quotes", data={"text": "“Serve every customer well.”", "author": "— Our founder"})
    assert res.status_code == 302
    q = Quote.query.one()
    assert (q.text, q.author, q.business_id) == ("Serve every customer well.", "Our founder", Business.query.first().id)
    assert client.post("/kigaliretail/notes/quotes", data={"text": "  "}).status_code == 302 and Quote.query.count() == 1
    notes = client.get("/kigaliretail/notes/").get_data(as_text=True)          # no page of its own: shown on Notes
    assert "Serve every customer well." in notes and 'id="quoteModal"' in notes
    assert client.get("/kigaliretail/notes/quotes").status_code == 405

    business_id = q.business_id
    assert quotes.for_business(business_id, EVEN)["text"] == "Serve every customer well."
    assert quotes.for_business(business_id, EVEN + timedelta(days=1))["text"] == "Serve every customer well."
    assert daily_quote_alerts(EVEN) == 2
    note = Notification.query.filter_by(key=f"quote:{EVEN.isoformat()}").first()
    assert "Serve every customer well." in note.body and "Our founder" in note.body

    client.post(f"/kigaliretail/notes/quotes/{q.id}/edit", data={"text": "Serve every customer very well.", "author": ""})
    assert db.session.get(Quote, q.id).text == "Serve every customer very well." and db.session.get(Quote, q.id).author is None
    client.post("/firm/logout")
    sign_in(username="sam")                                              # staff: can't add or change quotes
    assert client.post("/kigaliretail/notes/quotes", data={"text": "Mine"}).status_code in (302, 403)
    assert client.post(f"/kigaliretail/notes/quotes/{q.id}/delete").status_code in (302, 403)
    assert Quote.query.count() == 1
    page = client.get("/kigaliretail/notes/").get_data(as_text=True)
    assert "Serve every customer very well." in page                    # staff see the quotes …
    assert "/notes/quotes" not in page and "quoteModal" not in page     # … but can't add or change them


def test_other_businesses_never_get_your_quotes(client, make_user, sign_in):

    make_user()
    eric = make_user(business="Huye Shop", username="eric")
    sign_in()
    client.post("/kigaliretail/notes/quotes", data={"text": "Kigali only", "author": ""})
    q = Quote.query.one()
    assert quotes.for_business(eric.business_id, EVEN) is None
    client.post("/firm/logout")
    sign_in(business="Huye Shop", username="eric")
    assert client.post(f"/huyeshop/notes/quotes/{q.id}/delete").status_code == 404


def test_personal_favourites_and_the_daily_quote(app, client, signed_in, person):  # noqa: F811
    from app.models import PersonalNotification

    res = client.post(signed_in("/private/journal/quotes"), data={"text": "Little by little, a little becomes a lot.", "author": ""})
    assert res.status_code == 302 and Quote.query.one().personal_user_id == person.id
    page = client.get(signed_in("/private/journal")).get_data(as_text=True)              # shown on Journal, with the pop-up
    assert 'id="quote-modal"' in page
    assert "Little by little, a little becomes a lot." in page
    assert quotes.for_person(person.id, EVEN)["text"] == "Little by little, a little becomes a lot."
    with app.test_request_context():
        assert daily_quote_alerts(EVEN) == 1                            # no business here: just the person
        assert daily_quote_alerts(EVEN) == 0                            # once a day
    n = PersonalNotification.query.filter_by(kind="quote").one()
    assert "Little by little" in n.body and n.endpoint == "personal.journal.index"
