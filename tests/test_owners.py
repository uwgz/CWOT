"""Owners: a CountWell Personal account linked to a business, both sides confirming the link (password + emailed code)
and every transfer of money between them (app/utils/owners.py)."""
import re

import pytest
from flask import current_app, g

from app.extensions import db
from app.models import (Business, Notification, OwnerLink, OwnerTransfer, PersonalAccount, PersonalNotification,
                        PersonalSetting, PersonalTransaction, PersonalUser, Role, Transaction)
from app.models.personal.finance import AccountType, TransactionType
from app.routes.personal.accounts.services import create_default_account, get_accounts
from tests.conftest import PASSWORD as BIZ_PASSWORD, enter_code

EMAIL, PASSWORD = "jean@example.com", "MyNewPass123"
SETTINGS = "/kigaliretail/settings/"
FINANCE = "/kigaliretail/finance/"


class Browser:
    """A test client for one side. The tests share one app context, so Flask-Login's cached user is dropped
    before every request (otherwise the other side's sign-in would carry over)."""

    def __init__(self, client):
        self.client = client

    def __getattr__(self, name):
        method = getattr(self.client, name)

        def call(*args, **kwargs):
            g.pop("_login_user", None)
            return method(*args, **kwargs)
        return call


def take_confirm_code():
    outbox = current_app.extensions.setdefault("mail_outbox", [])
    for i in range(len(outbox) - 1, -1, -1):
        found = re.search(r": (\d{6})$", outbox[i]["subject"])
        if found and "sign-in code" not in outbox[i]["subject"]:
            outbox.pop(i)
            return found.group(1)
    raise AssertionError("No confirmation code was emailed")


@pytest.fixture
def person(app):
    user = PersonalUser(name="Jean Habimana", email=EMAIL)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.flush()
    db.session.add(PersonalSetting(user_id=user.id, base_currency="RWF"))
    db.session.flush()
    db.session.refresh(user)
    create_default_account(user)
    db.session.add(PersonalAccount(user_id=user.id, name="Dollar account", type=AccountType.SAVINGS, currency="USD", opening=5000,
                                   last_four="000000001234"))
    db.session.commit()
    return user


@pytest.fixture
def sides(app, client, make_user, sign_in, person):
    """(business browser, personal browser, personal address helper): an administrator and the person, signed in."""
    make_user()
    make_user(username="mgr", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    biz = Browser(client)
    sign_in()
    me = Browser(app.test_client())
    me.post("/private/login", data={"email": EMAIL, "password": PASSWORD})
    g.pop("_login_user", None)
    assert enter_code(me.client, "/private").status_code == 302

    def at(path):
        return f"/{db.session.get(PersonalUser, person.id).username}/{path}"
    return biz, me, at


def dollar(person):
    return PersonalAccount.query.filter_by(user_id=person.id, name="Dollar account").one()


def balance(person, name):
    return next(a["balance"] for a in get_accounts(person) if a["name"] == name)


def member(name="Jean Habimana"):
    """Every owner is on the team."""
    from app.models import Employee

    first, last = name.split(" ", 1)
    business = Business.query.filter_by(username="kigaliretail").one()
    e = Employee(business_id=business.id, first_name=first, last_name=last, job_title="Partner", salary=0)
    db.session.add(e)
    db.session.commit()
    return e


def link_both_sides(biz, me, at):
    me.post(at("accounts/businesses/link"), data={"biz_handle": "kigaliretail", "secret_check": PASSWORD})
    assert me.post(at("accounts/businesses/code"), data={"code": take_confirm_code()}).status_code == 302
    link = OwnerLink.query.one()
    biz.post(SETTINGS + f"owners/{link.code}/approve", data={"employee": member().id, "secret_check": BIZ_PASSWORD})
    assert biz.post(SETTINGS + "owners/code", data={"code": take_confirm_code()}).status_code == 302
    return db.session.get(OwnerLink, link.id)


def test_both_sides_confirm_the_link_with_password_and_code(sides, person):
    biz, me, at = sides
    wrong = me.post(at("accounts/businesses/link"), data={"biz_handle": "kigaliretail", "secret_check": "nope"})
    assert wrong.status_code == 302 and OwnerLink.query.count() == 0
    with pytest.raises(AssertionError):
        take_confirm_code()                                                 # no code without the password

    me.post(at("accounts/businesses/link"), data={"biz_handle": "kigaliretail", "secret_check": PASSWORD})
    assert OwnerLink.query.count() == 0                                     # not before the code
    bad = me.post(at("accounts/businesses/code"), data={"code": "000000"})
    assert bad.status_code == 422
    assert me.post(at("accounts/businesses/code"), data={"code": take_confirm_code()}).status_code == 302
    link = OwnerLink.query.one()
    assert link.status == "asked" and link.person_name == "Jean Habimana"
    assert Notification.query.filter_by(kind="owner").count() == 1          # the administrator, not the manager
    assert "Settings" in biz.get(SETTINGS).get_data(as_text=True)

    jean = member()
    biz.post(SETTINGS + f"owners/{link.code}/approve", data={"secret_check": BIZ_PASSWORD})
    biz.post(SETTINGS + f"owners/{link.code}/approve", data={"employee": jean.id, "secret_check": "nope"})
    with pytest.raises(AssertionError):
        take_confirm_code()                                                 # no team member, or a wrong password
    biz.post(SETTINGS + f"owners/{link.code}/approve", data={"employee": jean.id, "secret_check": BIZ_PASSWORD})
    assert db.session.get(OwnerLink, link.id).status == "asked"            # not before the code
    assert biz.post(SETTINGS + "owners/code", data={"code": take_confirm_code()}).status_code == 302
    link = db.session.get(OwnerLink, link.id)
    stake = link.account
    assert link.employee_id == jean.id
    assert link.status == "active" and stake.name == "Kigali Retail" and stake.type.value == "investment"
    assert stake.currency == "RWF" and stake.user_id == person.id
    others = {a.last_four[-4:] for a in PersonalAccount.query.filter(PersonalAccount.user_id == person.id,
                                                                      PersonalAccount.id != stake.id)}
    assert stake.last_four[-4:] != "0000" and stake.last_four[-4:] not in others   # not like Cash in hand
    assert PersonalNotification.query.filter_by(user_id=person.id, kind="owner").count() == 2   # asked, approved
    assert "Your business" in me.get(at("accounts")).get_data(as_text=True)


def test_money_in_is_recorded_once_the_business_confirms_what_arrived(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    me.post(at(f"accounts/businesses/{link.code}/send"),
            data={"account_id": dollar(person).id, "amount": "1000", "expected": "1400000", "note": "For the new shop"})
    t = OwnerTransfer.query.one()
    assert t.status == "waiting_business" and t.business_amount == 1400000 and t.person_amount == 1000
    assert Transaction.query.filter_by(source="owner").count() == 0          # nothing yet
    assert balance(person, "Dollar account") == 5000
    assert "It arrived" in biz.get(FINANCE).get_data(as_text=True)          # confirmed in Finance …
    assert "It arrived" not in biz.get(SETTINGS).get_data(as_text=True)     # … Settings is for linking only

    biz.post(FINANCE + f"owners/money/{t.code}/confirm", data={"received": "1390000", "fee_payer": "person"})
    t = db.session.get(OwnerTransfer, t.id)
    assert t.status == "done" and t.business_received == 1390000
    income = Transaction.query.filter_by(source="owner").one()
    assert income.kind == "fin_in" and income.category == "Owner investment" and income.amount == 1390000
    assert balance(person, "Dollar account") == 4000                          # the full 1,000 USD left …
    assert balance(person, "Kigali Retail") == 1390000                        # … what arrived is the stake
    fee = PersonalTransaction.query.filter_by(user_id=person.id, type=TransactionType.EXPENSE).one()
    assert fee.amount == pytest.approx(-7.14, abs=0.01)                       # 10,000 RWF less arrived, in USD
    assert biz.post(FINANCE + f"owners/money/{t.code}/confirm", data={"received": "1"}).status_code == 302
    assert Transaction.query.filter_by(source="owner").count() == 1          # never twice


def test_the_business_can_carry_the_bank_fee(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    cash = PersonalAccount.query.filter_by(user_id=person.id, name="Cash in hand").one()
    cash.opening = 600000
    db.session.commit()
    me.post(at(f"accounts/businesses/{link.code}/send"), data={"account_id": cash.id, "amount": "500000"})
    t = OwnerTransfer.query.one()
    assert t.business_amount == 500000                                       # same currency: no conversion
    biz.post(FINANCE + f"owners/money/{t.code}/confirm", data={"received": "498000", "fee_payer": "business"})
    entries = {(x.kind, x.category): x.amount for x in Transaction.query.filter_by(source="owner")}
    assert entries == {("fin_in", "Owner investment"): 500000, ("expense", "Taxes & fees"): 2000}
    assert balance(person, "Kigali Retail") == 500000 and balance(person, "Cash in hand") == 100000


def test_money_out_is_recorded_once_the_person_confirms(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    biz.post(FINANCE + "owners/send", data={"owner": link.code, "amount": "300000", "kind": "profit", "note": "November"})
    t = OwnerTransfer.query.one()
    assert t.status == "waiting_person" and Transaction.query.filter_by(source="owner").count() == 0
    told = PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"owner-out:{t.id}").one()
    assert told.business_id == link.business_id                             # the business sends it, not the platform
    from app.models.mixins import utc_naive
    from app.routes.personal.notifications.services import deliver_pending

    # (no mail server in tests: each email "fails" and waits for the next try, so send this one on its own)
    PersonalNotification.query.filter(PersonalNotification.id != told.id).update({"emailed_at": utc_naive()})
    db.session.commit()
    deliver_pending(db.session.get(PersonalUser, person.id))
    mail = next(m for m in current_app.extensions["mail_outbox"] if "is sending you" in m["subject"])
    assert mail["subject"].startswith("Kigali Retail is sending you") and "Sent by Kigali Retail through CountWell One" in mail["text"]
    biz.post(FINANCE + "owners/send", data={"owner": link.code, "amount": "5000", "kind": "profit", "note": "  "})
    assert OwnerTransfer.query.count() == 1                                  # a note is required
    cash = PersonalAccount.query.filter_by(user_id=person.id, name="Cash in hand").one()
    me.post(at(f"accounts/businesses/money/{t.code}/confirm"), data={"account_id": cash.id, "received": "300000"})
    out = Transaction.query.filter_by(source="owner").one()
    assert out.kind == "fin_out" and out.category == "Owner withdrawal" and out.amount == 300000
    income = PersonalTransaction.query.filter_by(user_id=person.id, type=TransactionType.INCOME).one()
    assert income.amount == 300000 and income.category == "Business Revenue"
    assert balance(person, "Kigali Retail") == 0                             # profit: the stake doesn't change

    biz.post(FINANCE + "owners/send", data={"owner": link.code, "amount": "100000", "kind": "capital", "note": "Part of the capital"})
    t2 = OwnerTransfer.query.filter_by(kind="capital").one()
    me.post(at(f"accounts/businesses/money/{t2.code}/refuse"))
    assert db.session.get(OwnerTransfer, t2.id).status == "declined"
    assert Transaction.query.filter_by(source="owner").count() == 1


def test_only_the_right_people(sides, person, app, make_user, sign_in):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    biz.post("/firm/logout")
    g.pop("_login_user", None)
    sign_in(username="mgr")                                                  # managers can't approve or send
    assert biz.post(FINANCE + "owners/send", data={"owner": link.code, "amount": "1", "kind": "profit", "note": "x"}).status_code == 403
    assert 'id="owners"' not in biz.get(SETTINGS).get_data(as_text=True)
    # another business can't reach this link
    other = make_user(business="Other Shop", username="ann.o", email="ann@example.com")
    biz.post("/firm/logout")
    g.pop("_login_user", None)
    sign_in(business="Other Shop", username="ann.o")
    assert biz.post(f"/{other.business.username}/settings/owners/{link.code}/end").status_code == 404
    # the stake account can't be deleted while linked
    me.post(at(f"accounts/{link.account_id}/delete"))
    assert db.session.get(PersonalAccount, link.account_id) is not None


def test_either_side_ends_the_link_and_waiting_money_is_cancelled(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    me.post(at(f"accounts/businesses/{link.code}/send"), data={"account_id": dollar(person).id, "amount": "10", "expected": "14000"})
    me.post(at(f"accounts/businesses/{link.code}/end"))
    assert db.session.get(OwnerLink, link.id).status == "ended"
    assert OwnerTransfer.query.one().status == "cancelled"
    assert db.session.get(PersonalAccount, link.account_id) is not None     # the account stays
    me.post(at(f"accounts/{link.account_id}/delete"))
    assert db.session.get(PersonalAccount, link.account_id) is None         # now it can go


def test_a_business_in_a_currency_personal_doesnt_count_in(sides, person):
    biz, me, at = sides
    db.session.get(Business, Business.find("kigaliretail").id).currency = "UGX"
    db.session.commit()
    me.post(at("accounts/businesses/link"), data={"biz_handle": "kigaliretail", "secret_check": PASSWORD})
    with pytest.raises(AssertionError):
        take_confirm_code()
    assert OwnerLink.query.count() == 0


def test_a_transfer_to_the_business_from_transactions_waits_for_the_business(sides, person):
    """Transactions → Add → Transfer to the business's account: sent to the business, recorded once it confirms."""
    from datetime import date

    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    today = date.today().isoformat()
    me.post(at("transactions/new"), data={"kind": "transfer", "account_id": dollar(person).id, "to_account_id": link.account_id,
                                          "amount": "100", "received": "142000", "date": today,
                                          "category": "Internal Account Transfer", "note": "Stock for December"})
    t = OwnerTransfer.query.one()
    assert t.status == "waiting_business" and t.business_amount == 142000 and t.note == "Stock for December"
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 0          # nothing recorded yet
    assert "Waiting for Kigali Retail" in me.get(at("transactions")).get_data(as_text=True)

    biz.post(FINANCE + f"owners/money/{t.code}/confirm", data={"received": "142000"})
    legs = PersonalTransaction.query.filter_by(user_id=person.id).all()
    assert sorted(x.amount for x in legs) == [-100, 142000]
    # what both sides agreed can't be changed or removed on one side only
    me.post(at(f"transactions/{legs[0].id}/delete"))
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 2
    # money doesn't come out of the stake by hand, and nothing is typed straight into it
    me.post(at("transactions/new"), data={"kind": "transfer", "account_id": link.account_id, "to_account_id": dollar(person).id,
                                          "amount": "1000", "date": today, "category": "Internal Account Transfer", "note": "x"})
    me.post(at("transactions/new"), data={"kind": "income", "account_id": link.account_id, "amount": "1000", "date": today,
                                          "category": "Business Revenue", "note": "x"})
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 2 and OwnerTransfer.query.count() == 1


def _money_in(biz, me, at, person, link, fee_payer="person"):
    me.post(at(f"accounts/businesses/{link.code}/send"),
            data={"account_id": dollar(person).id, "amount": "1000", "expected": "1400000", "note": "For the shop"})
    t = OwnerTransfer.query.filter_by(status="waiting_business").one()
    biz.post(FINANCE + f"owners/money/{t.code}/confirm", data={"received": "1390000", "fee_payer": fee_payer})
    return db.session.get(OwnerTransfer, t.id)


def test_undo_needs_both_sides_and_removes_everything(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    t = _money_in(biz, me, at, person, link)
    assert Transaction.query.filter_by(source="owner").count() == 1
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 3     # two transfer legs + the fee
    page = me.get(at("transactions")).get_data(as_text=True)
    assert "Change it from Accounts" in page and "Ask to undo" not in page          # buttons off, no Undo here
    fee = PersonalTransaction.query.filter_by(user_id=person.id, type=TransactionType.EXPENSE).one()
    me.post(at(f"transactions/{fee.id}/delete"))                                    # not deleted on one side only
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 3

    me.post(at(f"accounts/businesses/money/{t.code}/undo"), data={"reason": "Wrong account"})
    t = db.session.get(OwnerTransfer, t.id)
    assert t.undo_asked_by == "person" and t.status == "done"
    me.post(at(f"accounts/businesses/money/{t.code}/undo/agree"))                   # the asker can't agree itself
    assert db.session.get(OwnerTransfer, t.id).status == "done"
    assert "Wrong account" in biz.get(FINANCE).get_data(as_text=True)

    biz.post(FINANCE + f"owners/money/{t.code}/undo/agree")
    t = db.session.get(OwnerTransfer, t.id)
    assert t.status == "undone" and t.undo_asked_by is None
    assert Transaction.query.filter_by(source="owner").count() == 0
    assert PersonalTransaction.query.filter_by(user_id=person.id).count() == 0
    assert balance(person, "Dollar account") == 5000 and balance(person, "Kigali Retail") == 0
    me.post(at(f"accounts/businesses/money/{t.code}/undo"))                          # once
    assert db.session.get(OwnerTransfer, t.id).undo_asked_by is None


def test_undo_can_be_kept_or_taken_back(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    t = _money_in(biz, me, at, person, link, fee_payer="business")
    assert Transaction.query.filter_by(source="owner").count() == 2                 # investment + bank fee

    biz.post(FINANCE + f"owners/money/{t.code}/undo")
    assert db.session.get(OwnerTransfer, t.id).undo_asked_by == "business"
    me.post(at(f"accounts/businesses/money/{t.code}/undo/keep"))                    # the owner keeps it
    t = db.session.get(OwnerTransfer, t.id)
    assert t.status == "done" and t.undo_asked_by is None
    assert Transaction.query.filter_by(source="owner").count() == 2

    biz.post(FINANCE + f"owners/money/{t.code}/undo")
    biz.post(FINANCE + f"owners/money/{t.code}/undo/keep")                          # taken back by the asker
    assert db.session.get(OwnerTransfer, t.id).undo_asked_by is None

    biz.post(FINANCE + f"owners/money/{t.code}/undo")
    me.post(at(f"accounts/businesses/money/{t.code}/undo/agree"))
    assert db.session.get(OwnerTransfer, t.id).status == "undone"
    assert Transaction.query.filter_by(source="owner").count() == 0                 # the fee too


def test_only_recent_transfers_can_be_undone(sides, person):
    from datetime import date, timedelta

    from app.utils import owners

    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    t = _money_in(biz, me, at, person, link)
    assert owners.can_undo(t)
    t.happened_on = date.today() - timedelta(days=owners.UNDO_DAYS + 1)
    db.session.commit()
    me.post(at(f"accounts/businesses/money/{t.code}/undo"))
    t = db.session.get(OwnerTransfer, t.id)
    assert t.undo_asked_by is None and t.status == "done"
    assert Transaction.query.filter_by(source="owner").count() == 1


def test_an_added_owner_without_personal_is_recorded_right_away(app, client, make_user, sign_in):
    from datetime import date

    make_user()
    aline = member("Aline Uwase")
    sign_in()
    client.post(SETTINGS + "owners/add", data={"employee": "", "since": "2026-03-01"})
    assert OwnerLink.query.count() == 0                                     # a team member is required
    client.post(SETTINGS + "owners/add", data={"employee": str(aline.id), "since": "2026-03-01"})
    link = OwnerLink.query.one()
    assert link.status == "active" and link.person_id is None and not link.has_personal
    assert link.decided_at.date() == date(2026, 3, 1) and link.person_name == "Aline Uwase"
    client.post(SETTINGS + "owners/add", data={"employee": str(aline.id), "since": "2026-03-01"})
    assert OwnerLink.query.count() == 1                                     # not twice
    from app.utils.owners import team_choices

    assert aline not in team_choices(aline.business_id)
    aline.first_name = "Alina"
    db.session.commit()
    OwnerLink.query.filter_by(employee_id=aline.id).update({"person_name": aline.full_name})   # as update_employee does
    assert db.session.get(OwnerLink, link.id).person_name == "Alina Uwase"

    client.post(FINANCE + "owners/receive", data={"owner": link.code, "amount": "2000000", "date": "2026-03-02"})
    client.post(FINANCE + "owners/send", data={"owner": link.code, "amount": "150000", "kind": "profit",
                                               "note": "March", "date": "2026-03-31"})
    entries = {t.kind: t for t in Transaction.query.filter_by(source="owner")}
    assert entries["fin_in"].amount == 2000000 and entries["fin_in"].occurred_on == date(2026, 3, 2)
    assert entries["fin_out"].amount == 150000 and entries["fin_out"].category == "Owner withdrawal"
    assert {t.status for t in OwnerTransfer.query} == {"done"}
    from app.utils import owners

    assert owners.stake(link) == (2000000, 150000)
    page = client.get(FINANCE).get_data(as_text=True)
    assert "Alina Uwase" in page and "Recorded by the business" in page

    t = OwnerTransfer.query.filter_by(direction="out").one()
    t.happened_on = date.today()
    db.session.commit()
    client.post(FINANCE + f"owners/money/{t.code}/undo")                    # removed at once: nobody else to ask
    assert db.session.get(OwnerTransfer, t.id).status == "undone"
    assert Transaction.query.filter_by(source="owner").count() == 1

    client.post(SETTINGS + f"owners/{link.code}/end")
    assert db.session.get(OwnerLink, link.id).status == "ended"
    assert Transaction.query.filter_by(source="owner").count() == 1         # what was recorded stays


def test_money_the_business_received_waits_for_a_linked_owner(sides, person):
    biz, me, at = sides
    link = link_both_sides(biz, me, at)
    biz.post(FINANCE + "owners/receive", data={"owner": link.code, "amount": "500000", "date": "2026-12-01"})
    t = OwnerTransfer.query.one()
    assert t.status == "waiting_person" and t.direction == "in"
    assert Transaction.query.filter_by(source="owner").count() == 0           # not before the owner confirms
    assert PersonalNotification.query.filter_by(user_id=person.id, dedupe_key=f"owner-in-asked:{t.id}").count() == 1
    assert "received" in me.get(at("accounts")).get_data(as_text=True)

    cash = PersonalAccount.query.filter_by(user_id=person.id, name="Cash in hand").one()
    me.post(at(f"accounts/businesses/money/{t.code}/confirm"), data={"account_id": cash.id, "received": "500000"})
    t = db.session.get(OwnerTransfer, t.id)
    entry = Transaction.query.filter_by(source="owner").one()
    assert t.status == "done" and entry.kind == "fin_in" and entry.amount == 500000
    assert str(entry.occurred_on) == "2026-12-01"                            # the day the business gave
    assert balance(person, "Kigali Retail") == 500000

    biz.post(FINANCE + "owners/receive", data={"owner": link.code, "amount": "70000"})
    t2 = OwnerTransfer.query.filter_by(status="waiting_person").one()
    me.post(at(f"accounts/businesses/money/{t2.code}/refuse"))
    assert db.session.get(OwnerTransfer, t2.id).status == "declined"        # "not from me"
    assert Transaction.query.filter_by(source="owner").count() == 1


def test_an_added_owner_who_links_personal_stays_one_owner(sides, person):
    biz, me, at = sides
    jean = member()
    biz.post(SETTINGS + "owners/add", data={"employee": jean.id, "since": "2026-02-01"})
    added = OwnerLink.query.one()
    biz.post(FINANCE + "owners/receive", data={"owner": added.code, "amount": "400000", "date": "2026-02-02"})
    me.post(at("accounts/businesses/link"), data={"biz_handle": "kigaliretail", "secret_check": PASSWORD})
    me.post(at("accounts/businesses/code"), data={"code": take_confirm_code()})
    asked = OwnerLink.query.filter_by(status="asked").one()
    biz.post(SETTINGS + f"owners/{asked.code}/approve", data={"employee": jean.id, "secret_check": BIZ_PASSWORD})
    biz.post(SETTINGS + "owners/code", data={"code": take_confirm_code()})
    from app.utils import owners

    link = OwnerLink.query.one()                                            # one owner, now linked
    assert link.id == asked.id and link.has_personal and link.employee_id == jean.id
    assert str(link.decided_at.date()) == "2026-02-01"                      # owner since: as added
    assert owners.stake(link) == (400000, 0)                                # what was recorded stays theirs
    assert balance(person, "Kigali Retail") == 0                            # Personal starts from the link
    assert jean not in owners.team_choices(jean.business_id) and jean not in owners.link_choices(jean.business_id)
