"""A form sent twice (a double tap, a slow network) is saved once (app/utils/submit_once.py,
public/static/js/submit-once.js)."""
from app.models import Transaction
from tests.business.test_finance import money


def test_the_same_form_sent_twice_is_saved_once(client, make_user, sign_in):
    make_user()
    sign_in()
    data = {**money("expense"), "_once": "a1b2c3d4e5f6a7b8c9d0"}
    assert client.post("/kigaliretail/finance/expense", data=data).status_code == 302
    again = client.post("/kigaliretail/finance/expense", data=data, headers={"Referer": "/kigaliretail/finance/"})
    assert again.status_code == 303 and Transaction.query.count() == 1
    # a new form (a new token) is a new expense
    assert client.post("/kigaliretail/finance/expense", data={**data, "_once": "ffffeeeeddddcccc0001"}).status_code == 302
    assert Transaction.query.count() == 2


def test_every_page_sends_its_forms_once(client):
    assert "js/submit-once.js" in client.get("/firm/login").get_data(as_text=True)
    assert "js/submit-once.js" in client.get("/").get_data(as_text=True)
