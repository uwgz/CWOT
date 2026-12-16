"""Documentation › Payment details (+ Cash transfer): saved with the password and an emailed code; the whole number
only for its owner and administrators; whose it can be depends on the role; a salary can be paid to one."""
from flask import current_app

from app.extensions import db
from app.models import Employee, PaymentDetail, Role, Transaction
from tests.conftest import PASSWORD

URL = "/kigaliretail/documents/"


def code_from_email():
    outbox = current_app.extensions["mail_outbox"]
    mail = next(m for m in reversed(outbox) if m["subject"].startswith("Save payment details: "))
    return mail["subject"].rsplit(": ", 1)[1]


def add(client, owner, kind="MoMo", number="+250 781 919 980", password=PASSWORD):
    client.post(URL + "payment-details", data={"owner": owner, "kind": kind, "number": number, "password": password})
    return client.post(URL + "payment-details/code", data={"code": code_from_email()})


def team(make_user):
    boss = make_user()
    mary = make_user(username="mary.m", role=Role.MANAGER, name="Mary M")
    kevin = make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    people = {}
    for u, salary in ((mary, 300000), (kevin, 100000)):
        first, _, last = u.full_name.partition(" ")
        e = Employee(business_id=u.business_id, first_name=first, last_name=last, job_title="Cashier", salary=salary, user_id=u.id)
        db.session.add(e)
        people[u.username] = e
    db.session.commit()
    return boss, people


def test_saving_needs_the_password_and_the_code_and_the_number_stays_hidden(client, make_user, sign_in):
    boss, people = team(make_user)
    kevin = people["kevin.n"]
    sign_in()
    page = client.get(URL).get_data(as_text=True)
    assert "Documentation" in page and "Payment details" in page and "Cash transfer" in page

    client.post(URL + "payment-details", data={"owner": f"e:{kevin.id}", "kind": "MoMo", "number": "0781919980", "password": "wrong"})
    assert PaymentDetail.query.count() == 0                                      # a wrong password: nothing
    client.post(URL + "payment-details", data={"owner": f"e:{kevin.id}", "kind": "MoMo", "number": "0781919980", "password": PASSWORD})
    row = PaymentDetail.query.one()
    assert row.confirmed is False and "0781919980" not in row.number_secret and row.shown == "•••• 9980"
    assert "9980" not in client.get(URL).get_data(as_text=True)                  # not confirmed: nobody sees it
    client.post(URL + "payment-details/code", data={"code": code_from_email()})
    assert db.session.get(PaymentDetail, row.id).confirmed
    told = [m for m in current_app.extensions["mail_outbox"] if "Payment details saved for you" in m["subject"]]   # "Kigali Retail: …"
    assert told and told[-1]["to"] == "kevin.n@example.com" and "•••• 9980" in told[-1]["subject"]
    assert "0781919980" not in told[-1]["text"]                                  # never the whole number by email
    assert 'data-whole="0781919980"' in client.get(URL).get_data(as_text=True)   # administrators: the whole number

    add(client, "biz", kind="Bank", number="0012 3456 7890 4821")              # the business's own
    add(client, f"e:{kevin.id}", kind="PayPal", number="kevin@example.com")    # a kind typed by them

    client.post("/firm/logout")
    sign_in(username="mary.m")                                                   # a manager: masked, and whose
    page = client.get(URL).get_data(as_text=True)
    assert "•••• 9980" in page and "0781919980" not in page and "0012 3456 7890 4821" not in page and "•••• 4821" in page
    assert "PayPal" in page                                                      # the typed kind is offered to everyone
    assert client.post(URL + "payment-details", data={"owner": "biz", "kind": "Bank", "number": "1234",
                                                      "password": PASSWORD}).status_code == 302
    assert PaymentDetail.query.filter_by(kind="Bank").count() == 1               # managers can't add the business's

    client.post("/firm/logout")
    sign_in(username="kevin.n")                                                  # their own: the whole number
    page = client.get(URL).get_data(as_text=True)
    assert 'data-whole="0781919980"' in page
    other = PaymentDetail.query.filter_by(kind="Bank").one()
    client.post(URL + f"payment-details/{other.id}/delete")
    assert db.session.get(PaymentDetail, other.id) is not None                   # not theirs: can't remove


def test_a_salary_is_paid_to_saved_details(client, make_user, sign_in):
    boss, people = team(make_user)
    kevin = people["kevin.n"]
    sign_in()
    add(client, f"e:{kevin.id}")
    detail = PaymentDetail.query.one()
    page = client.get("/kigaliretail/employees/").get_data(as_text=True)
    assert 'id="pay_to"' in page and "9980" in page and "781 919 980" not in page and "0781919980" not in page
    from datetime import date

    from app.routes.business.finance.services import period_key

    client.post("/kigaliretail/finance/salary", data={"employee_id": kevin.id, "period": period_key(date.today()),
                                                    "paid_on": date.today().isoformat(), "amount": "100000", "bonus": "0",
                                                    "pay_to": str(detail.id), "return_to": "finance"})
    tx = Transaction.query.filter_by(kind="salary").one()
    assert tx.description.endswith("paid to MoMo •••• 9980")
    mail = next(m for m in reversed(current_app.extensions["mail_outbox"]) if "salary" in m["subject"].lower())
    assert mail["to"] == "kevin.n@example.com" and "100,000" in mail["text"] and "MoMo •••• 9980" in mail["text"]
