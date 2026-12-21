"""CountWell Personal: personal_… tables, /private/… sign-in pages, accounts created by the platform, and the main flows."""
import re
from datetime import date, timedelta

import pytest
from flask import g

from app.extensions import db
from app.models import (PersonalAccount, PersonalGoal, PersonalJournalEntry, PersonalLoan, PersonalSetting,
                        PersonalTransaction, PersonalUser)
from app.models.mixins import utc_naive
from tests.conftest import enter_code
from tests.test_platform import platform_sign_in

EMAIL, PASSWORD = "amina@example.com", "MyNewPass123"


@pytest.fixture
def person(app):
    """A personal user (base currency RWF) with their "Cash in hand" account."""
    from app.routes.personal.accounts.services import create_default_account

    user = PersonalUser(name="Amina K", email=EMAIL)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.flush()
    db.session.add(PersonalSetting(user_id=user.id, base_currency="RWF"))
    db.session.flush()
    db.session.refresh(user)
    create_default_account(user)
    db.session.commit()
    return user


@pytest.fixture
def signed_in(client, person):
    """Signs the person in; returns at(path) -> the address to open: at("/private/loans") is /amina.k/loans."""
    res = client.post("/private/login", data={"email": EMAIL, "password": PASSWORD})
    assert res.status_code == 302 and re.search(r"^/[a-z]+(\.[a-z]+)+/login/code/$", res.headers["Location"])   # at their own address
    assert enter_code(client, "/private").status_code == 302

    def at(path):
        """'/private/loans' -> '/amina.k/loans': signed-in pages live under the person's username."""
        username = db.session.get(PersonalUser, person.id).username
        return f"/{username}/{path[len('/private/'):]}" if path.startswith("/private/") else path
    return at


def fresh_browser(app):
    """A new test client that is really signed out. The tests share one app context, so Flask-Login's
    cached user (g._login_user) from the previous client would otherwise carry over."""
    g.pop("_login_user", None)
    return app.test_client()


def cash(person):
    return PersonalAccount.query.filter_by(user_id=person.id, name="Cash in hand").one()


# ---- one project ---------------------------------------------------------------------------------

def test_personal_tables_live_in_the_same_database_with_a_prefix(app):
    personal = [n for n in db.metadata.tables if n.startswith("personal_")]
    assert "personal_users" in personal and "personal_transactions" in personal
    assert "users" in db.metadata.tables                       # the business tables are still there, unprefixed


def test_personal_pages_are_part_of_the_app(app, client):
    names = {r.endpoint.rsplit(".", 1)[0] for r in app.url_map.iter_rules()}
    assert {"personal.auth", "personal.dashboard", "personal.accounts", "personal.transactions", "personal.loans",
            "personal.properties", "personal.goals", "personal.journal", "personal.notifications",
            "personal.settings"} <= names
    assert client.get("/private/login").status_code == 200
    chooser = client.get("/signin").data
    assert b"/private/login" in chooser and b"/altar/login" not in chooser          # the platform sign-in isn't offered here
    assert b"/altar/login" in client.get("/").data                              # only in the landing page footer


def test_one_landing_page_for_everybody(client):
    """"/" is the only landing page; /p just leads to the sign-in page, built like the others."""
    assert client.get("/").status_code == 200
    res = client.get("/private/")
    assert res.status_code == 302 and res.headers["Location"].endswith("/private/login")
    page = client.get("/private/login").data
    assert b"Sign in to CountWell Personal" in page and b"Forgot password?" in page
    assert b"loginModal" not in page                               # no pop-up log-in any more


# ---- accounts are created by the platform ---------------------------------------------------------

def test_platform_creates_a_personal_account_and_the_person_signs_in(app, client):
    platform_sign_in(client)
    res = client.post("/altar/personal", data={"name": "Marie Uwera", "email": "Marie@Example.com", "currency": "RWF"})
    assert res.status_code == 200 and b"personal account is ready" in res.data
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == "marie@example.com"
    link = re.search(r"https?://[^/\s]+(/private/reset-password/[^\s\"<]+)", mail["text"]).group(1)
    assert b"Marie Uwera" in client.get("/altar/personal").data

    person = fresh_browser(app)                                  # Marie's own browser
    assert person.get(link).status_code == 200
    res = person.post(link, data={"new_password": "MyNewPass123", "confirm_password": "MyNewPass123"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/private/login")   # then sign in with it
    assert b"doesn't work any more" in fresh_browser(app).get(link).data                     # the link works once

    other = fresh_browser(app)                                   # a fresh browser signs in with it
    other.post("/private/login", data={"email": "marie@example.com", "password": "MyNewPass123"})
    res = enter_code(other, "/private")
    assert res.status_code == 302 and "/marie.uwera/" in res.headers["Location"]     # made from the name
    page = other.get(res.headers["Location"], follow_redirects=True)
    assert page.status_code == 200 and b"Cash in hand" in page.data


def test_cannot_create_the_same_personal_account_twice(client):
    platform_sign_in(client)
    data = {"name": "Marie Uwera", "email": "marie@example.com", "currency": "RWF"}
    client.post("/altar/personal", data=data)
    res = client.post("/altar/personal", data=data)
    assert res.status_code == 422 and b"already has a CountWell Personal account" in res.data


def test_there_is_no_self_sign_up(app, client):
    """"Sign up" only explains how to ask CountWellOne for an account: nothing there creates one."""
    rules = [r for r in app.url_map.iter_rules() if r.rule.endswith("/signup")]
    assert [r.rule for r in rules] == ["/signup"] and all("POST" not in r.methods for r in rules)
    assert client.post("/signup").status_code == 405
    assert b'href="/signup?for=personal"' in client.get("/private/login").data


# ---- signing in ---------------------------------------------------------------------------------

def test_a_business_sign_in_is_not_a_personal_sign_in(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.get("/kigaliretail/sales/").status_code == 200
    res = client.get("/amina.k/dashboard")
    assert res.status_code == 302 and "/private/login" in res.headers["Location"]


def test_wrong_password_is_refused(client, person):
    res = client.post("/private/login", data={"email": EMAIL, "password": "nope"})
    assert res.status_code == 422 and b"Email or password is incorrect." in res.data


def test_forgot_password_emails_a_reset_link(app, client, person):
    res = client.post("/private/forgot-password", data={"who": EMAIL})
    assert res.status_code == 200 and b"Check your email" in res.data
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == EMAIL and "Reset your CountWell Personal password" in mail["subject"]
    link = re.search(r"https?://[^/\s]+(/private/reset-password/[^\s\"<]+)", mail["text"]).group(1)
    res = client.post(link, data={"new_password": "Another1234", "confirm_password": "Another1234"})
    assert res.status_code == 302
    assert db.session.get(PersonalUser, person.id).check_password("Another1234")


def test_unknown_email_gets_the_same_answer_and_no_email(app, client):
    before = len(app.extensions.get("mail_outbox", []))
    res = client.post("/private/forgot-password", data={"who": "nobody@example.com"})
    assert res.status_code == 200 and b"Check your email" in res.data          # the same answer
    assert len(app.extensions.get("mail_outbox", [])) == before


def test_personal_works_like_business_plain_addresses_one_keepalive_and_a_logout_button(client, signed_in):
    assert client.get(signed_in("/private/accounts")).status_code == 200      # /amina.k/accounts: no private token
    assert client.post("/keepalive").status_code == 204                  # the same keep-alive as business
    assert client.get("/private/logout").status_code == 405                    # signing out is a button (POST), as in business
    res = client.post("/private/logout")
    assert res.status_code == 302 and res.headers["Location"].endswith("/private/login")
    assert client.get(signed_in("/private/accounts")).status_code == 302      # signed out
    assert client.post("/keepalive").status_code == 401                  # nobody signed in


# ---- pages ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("page", ["/private/dashboard", "/private/accounts", "/private/transactions",
                                  "/private/loans", "/private/properties", "/private/goals", "/private/journal",
                                  "/private/notifications", "/private/settings"])
def test_every_page_opens(client, signed_in, page):
    assert client.get(signed_in(page)).status_code == 200


def test_add_account_and_a_credit_card_owes_money(client, signed_in, person):
    res = client.post(signed_in("/private/accounts/new"), data={
        "name": "Visa", "last_four": "1234", "type": "credit", "currency": "RWF", "balance": "50000"})
    assert res.status_code == 302
    visa = PersonalAccount.query.filter_by(user_id=person.id, name="Visa").one()
    assert visa.opening == -50000 and visa.last_four.endswith("1234")


def test_account_form_problems_are_shown_and_nothing_is_saved(client, signed_in, person):
    client.post(signed_in("/private/accounts/new"), data={
        "name": "Visa", "last_four": "12", "type": "credit", "currency": "RWF", "balance": "1"})
    assert PersonalAccount.query.filter_by(user_id=person.id).count() == 1
    with client.session_transaction() as s:
        assert "Check the account name, last four digits, type and currency." in str(s.get("_flashes"))


def test_income_expense_and_transfer(client, signed_in, person):
    from app.models.personal.finance import AccountType
    from app.routes.personal.accounts.services import get_accounts

    bank = PersonalAccount(user_id=person.id, name="Bank", type=AccountType.CHEQUING, currency="RWF", opening=0, last_four="000000004821")
    db.session.add(bank)
    db.session.commit()
    today = date.today().isoformat()
    url = signed_in("/private/transactions/new")
    client.post(url, data={"kind": "income", "account_id": bank.id, "amount": "100000", "date": today,
                           "category": "Salary", "note": "Pay"})
    client.post(url, data={"kind": "expense", "account_id": bank.id, "amount": "20000", "date": today,
                           "category": "Groceries", "note": "Market"})
    client.post(url, data={"kind": "transfer", "account_id": bank.id, "to_account_id": cash(person).id,
                           "amount": "30000", "date": today, "category": "Internal Account Transfer", "note": "Cash out"})
    balances = {a["name"]: a["balance"] for a in get_accounts(person)}
    assert balances == {"Cash in hand": 30000, "Bank": 50000}


def test_download_transactions_as_pdf_or_excel(client, signed_in, person):
    from io import BytesIO

    from openpyxl import load_workbook

    from app.models.personal.finance import AccountType

    today = date.today().isoformat()
    url = signed_in("/private/transactions/new")
    client.post(url, data={"kind": "income", "account_id": cash(person).id, "amount": "100000", "date": today,
                           "category": "Salary", "note": "Pay"})
    client.post(url, data={"kind": "expense", "account_id": cash(person).id, "amount": "20000", "date": today,
                           "category": "Groceries", "note": "=1+1"})
    page = client.get(signed_in("/private/transactions")).get_data(as_text=True)
    assert 'data-open="export-modal"' in page and "Download CSV" not in page

    pdf = client.get(signed_in("/private/transactions/export?format=pdf&type=all&period=this_month"))
    assert pdf.status_code == 200 and pdf.mimetype == "application/pdf" and pdf.data[:4] == b"%PDF"
    assert "attachment" in pdf.headers["Content-Disposition"]

    xl = client.get(signed_in("/private/transactions/export?format=xlsx&type=expense&period=all"))
    ws = load_workbook(BytesIO(xl.data))["Transactions"]
    cells = [c.value for row in ws.iter_rows() for c in row]
    assert "Amina K" in " ".join(str(c) for c in cells if c) and -20000 in cells and 100000 not in cells   # expenses only
    assert "=1+1" in cells and ws.cell(row=6, column=3).data_type == "s"                                  # text, not a formula
    bank = PersonalAccount(user_id=person.id, name="Bank", type=AccountType.CHEQUING, currency="RWF", opening=0,
                           last_four="000000004821")
    db.session.add(bank)
    db.session.commit()
    client.post(url, data={"kind": "transfer", "account_id": cash(person).id, "to_account_id": bank.id, "amount": "5000",
                           "date": today, "category": "Internal Account Transfer", "note": "To the bank"})
    xl = client.get(signed_in("/private/transactions/export?format=xlsx&type=transfer&period=all"))
    row = [c.value for c in load_workbook(BytesIO(xl.data))["Transactions"][6]]
    assert row[3] == "Transfer" and row[5] == "Internal Account Transfer"                                 # its category

    assert client.get(signed_in("/private/transactions/export?format=docx")).status_code == 404
    assert client.get(signed_in("/private/transactions/export.csv")).status_code == 404
    bad = client.get(signed_in("/private/transactions/export?format=pdf&period=custom&from=nope&to=2026-01-01"))
    assert bad.status_code == 302                                                                         # back, with a message


def test_a_transaction_needs_a_category_from_the_list(client, signed_in, person):
    client.post(signed_in("/private/transactions/new"), data={
        "kind": "expense", "account_id": cash(person).id, "amount": "500", "date": date.today().isoformat(),
        "category": "Made up", "note": "x"})
    assert PersonalTransaction.query.count() == 0


def test_lend_and_get_repaid(client, signed_in, person):
    acct = cash(person)
    client.post(signed_in("/private/loans/new"), data={
        "person": "Eric", "direction": "lent", "currency": "RWF", "principal": "40000", "rate": "0",
        "start_date": date.today().isoformat(), "due_date": (date.today() + timedelta(days=30)).isoformat(),
        "account_id": acct.id})
    loan = PersonalLoan.query.one()
    assert [t.amount for t in PersonalTransaction.query.filter_by(loan_id=loan.id)] == [-40000]
    client.post(signed_in(f"/private/loans/{loan.id}/repaid"), data={
        "account_id": acct.id, "date": date.today().isoformat(), "amount": "42000"})
    assert db.session.get(PersonalLoan, loan.id).repaid
    assert sorted(t.amount for t in PersonalTransaction.query.filter_by(loan_id=loan.id)) == [-40000, 42000]


def test_a_loan_is_repaid_little_by_little_and_can_go_over(client, signed_in, person):
    from app.routes.personal.loans.services import loan_rows, loan_totals

    acct = cash(person)
    client.post(signed_in("/private/loans/new"), data={
        "person": "M Tity", "direction": "lent", "currency": "RWF", "principal": "10000", "rate": "10",
        "start_date": date.today().isoformat(), "due_date": (date.today() + timedelta(days=30)).isoformat(),
        "account_id": acct.id})
    loan = PersonalLoan.query.one()
    assert loan.total_due == 11000 and loan.left == 11000

    def pay(amount, **more):
        return client.post(signed_in(f"/private/loans/{loan.id}/repaid"), data={
            "account_id": acct.id, "date": date.today().isoformat(), "amount": amount, **more})

    pay("4000")
    loan = db.session.get(PersonalLoan, loan.id)
    assert not loan.repaid and loan.paid == 4000 and loan.left == 7000
    from app.utils.currency import to_base

    lent, owed = loan_totals(loan_rows(person))                          # net worth: 10,000 lent − 4,000 back,
    assert round(lent, 6) == round(to_base(6000, "RWF"), 6) and owed == 0   # in the person's main currency
    page = client.get(signed_in("/private/loans")).get_data(as_text=True)
    assert "Partly repaid" in page and "left" in page
    pay("3000")
    assert not db.session.get(PersonalLoan, loan.id).repaid
    pay("4500")                                                          # more than the 4,000 left: fine
    loan = db.session.get(PersonalLoan, loan.id)
    assert loan.repaid and loan.paid == 11500 and loan.left == 0
    assert sorted(t.amount for t in PersonalTransaction.query.filter_by(loan_id=loan.id)) == [-10000, 3000, 4000, 4500]
    assert pay("100").status_code == 302 and db.session.get(PersonalLoan, loan.id).paid == 11500   # closed: nothing more


def test_a_loan_can_be_closed_for_less(client, signed_in, person):
    acct = cash(person)
    client.post(signed_in("/private/loans/new"), data={
        "person": "Eric", "direction": "borrowed", "currency": "RWF", "principal": "5000", "rate": "0",
        "start_date": date.today().isoformat(), "due_date": (date.today() + timedelta(days=30)).isoformat(),
        "account_id": acct.id})
    loan = PersonalLoan.query.one()
    client.post(signed_in(f"/private/loans/{loan.id}/repaid"), data={
        "account_id": acct.id, "date": date.today().isoformat(), "amount": "4000", "close": "y"})
    loan = db.session.get(PersonalLoan, loan.id)
    assert loan.repaid and loan.paid == 4000


def test_goal_must_be_positive(client, signed_in, person):
    later = (date.today() + timedelta(days=365)).isoformat()
    client.post(signed_in("/private/goals/set"), data={"amount": "-5", "target_date": later})
    assert PersonalGoal.query.count() == 0
    client.post(signed_in("/private/goals/set"), data={"amount": "1000000"})                 # every goal has a date
    assert PersonalGoal.query.count() == 0
    client.post(signed_in("/private/goals/set"), data={"amount": "1000000",
                                                        "target_date": (date.today() + timedelta(days=5)).isoformat()})
    assert PersonalGoal.query.count() == 0                                                     # at least a month away
    client.post(signed_in("/private/goals/set"), data={"amount": "1000000", "target_date": later})
    g = PersonalGoal.query.one()
    assert g.amount == 1000000 and g.target_date.isoformat() == later


def test_changing_the_base_currency_converts_the_goal(client, signed_in, person):
    from app.utils.currency import RATES

    db.session.add(PersonalGoal(user_id=person.id, amount=1000))
    db.session.commit()
    client.post(signed_in("/private/settings/currency"), data={"base": "CAD"})
    assert db.session.get(PersonalSetting, person.setting.id).base_currency == "CAD"
    assert PersonalGoal.query.one().amount == pytest.approx(round(1000 * RATES["CAD"] / RATES["RWF"], 2))


def test_journal_entry_with_mood(client, signed_in, person):
    from app.models.personal.journal import MOODS

    client.post(signed_in("/private/journal"), data={"title": "Day one", "body": "<b>Hello</b>", "mood": MOODS[0]})
    entry = PersonalJournalEntry.query.one()
    assert entry.title == "Day one" and "Hello" in entry.body
    client.post(signed_in("/private/journal"), data={"title": "No mood", "body": "x", "mood": "angry"})
    assert PersonalJournalEntry.query.count() == 1


# ---- emails ------------------------------------------------------------------------------------

def test_new_password_follows_the_same_rules_as_business(app, client, person):
    from app.routes.personal.auth.services import reset_link

    with app.test_request_context():
        link = reset_link(person).split("localhost", 1)[1]
    res = client.post(link, data={"new_password": "onlyletters", "confirm_password": "onlyletters"})
    assert res.status_code == 200 and b"a number" in res.data
    assert db.session.get(PersonalUser, person.id).check_password(PASSWORD)


def test_inactivity_warning_then_heir_email(app, person):
    from app.routes.personal.settings.services import run_inactivity_check

    person.heir_email, person.heir_dial, person.heir_phone = "heir@example.com", "+250", "788000000"
    person.last_active = utc_naive() - timedelta(days=720)
    db.session.commit()
    with app.test_request_context():
        assert run_inactivity_check() == (1, 0)
    assert app.extensions["mail_outbox"][-1]["to"] == EMAIL

    person.last_active = utc_naive() - timedelta(days=731)
    person.inactivity_warned_at = utc_naive() - timedelta(days=15)
    db.session.commit()
    with app.test_request_context():
        assert run_inactivity_check() == (0, 1)
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == "heir@example.com" and "/private/reset-password/" in mail["text"]


def test_personal_sign_in_needs_the_emailed_code(app, client, person):
    client.post("/private/login", data={"email": EMAIL, "password": PASSWORD})
    assert client.get("/amina.k/dashboard").status_code == 302              # password alone: not signed in
    mail = app.extensions["mail_outbox"][-1]
    assert mail["to"] == EMAIL and "sign-in code" in mail["subject"]
    res = enter_code(client, "/private")
    assert res.status_code == 302 and client.get("/amina.k/dashboard", follow_redirects=True).status_code == 200


def test_personal_idle_sign_out_comes_back_to_the_page(client, signed_in):
    import time
    from config import IDLE_TIMEOUT

    page = signed_in("/private/loans")
    with client.session_transaction() as s:
        s["last"] = time.time() - IDLE_TIMEOUT - 60
    res = client.get(page)
    loc = res.headers["Location"]
    assert res.status_code == 302 and loc.startswith("/private/login?") and "timeout=1" in loc and "loans" in loc


def test_a_scheduled_transaction_counts_once_its_day_has_come(app, person):
    """Today's balance and net worth leave out a transaction dated later (it is shown as scheduled)."""
    from app.models import PersonalTransaction
    from app.models.personal.finance import TransactionType
    from app.routes.personal.accounts.services import get_accounts

    acct = cash(person)
    db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=date.today(), amount=5000,
                                       type=TransactionType.INCOME, category="Salary", note="Pay"))
    db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=date.today() + timedelta(days=3),
                                       amount=-2000, type=TransactionType.EXPENSE, category="Groceries", note="Later"))
    db.session.commit()
    assert [a["balance"] for a in get_accounts(person) if a["id"] == acct.id] == [5000]


def test_a_monthly_payment_on_the_31st_stays_on_the_last_day(app, person):
    """31 Jan → 28 Feb → 31 Mar (not the 28th for good); a payment on the 28th stays on the 28th."""
    from app.models import PersonalTransaction
    from app.models.personal.finance import RecurringFrequency, TransactionType
    from app.routes.personal.transactions.services import next_date, series_day

    acct = cash(person)
    first = PersonalTransaction(user_id=person.id, account_id=acct.id, date=date(2026, 1, 31), amount=-500,
                                type=TransactionType.EXPENSE, category="Rent & Mortgage", note="Rent")
    feb = PersonalTransaction(user_id=person.id, account_id=acct.id, date=date(2026, 2, 28), amount=-500,
                              type=TransactionType.EXPENSE, category="Rent & Mortgage", note="Rent")
    db.session.add_all([first, feb])
    db.session.commit()
    assert series_day(feb) == 31
    assert next_date(feb.date, RecurringFrequency.MONTHLY, series_day(feb)) == date(2026, 3, 31)
    assert next_date(date(2026, 2, 28), RecurringFrequency.MONTHLY, 28) == date(2026, 3, 28)


def test_phones_get_one_menu_button_and_the_picture_holds_the_rest(client, signed_in):
    """On phones the top bar is like CountWell Business: a menu button, the title, the picture. Tapping the picture
    opens Goals, Notifications, Night mode, Language, Settings and Sign out."""
    page = client.get(signed_in("/private/transactions")).get_data(as_text=True)
    assert "phone-burger" in page and "data-me-btn" in page
    menu = page.split("data-me-menu", 1)[1].split("</header>", 1)[0]
    for word in ("Goals", "Notifications", "Night mode", "Day mode", "Settings", "Sign out", "EN → FR"):
        assert word in menu


def test_french_side_menu_and_category_hint(client, signed_in):
    """In French the side menu and the pop-up's hints are in French too (they come from variables and the page's script)."""
    client.post("/language", data={"lang": "fr"})
    page = client.get(signed_in("/private/transactions")).get_data(as_text=True)
    assert "Tableau de bord" in page and "Biens" in page and "Prêts" in page
    assert "Choisissez d'abord le type" in page or "Choisissez d\\u0027abord le type" in page


def test_settings_show_what_is_saved_and_change_in_a_pop_up(client, person, signed_in):
    from flask import url_for

    with client.application.test_request_context():
        url = url_for("personal.settings.index")
    page = client.get(url).get_data(as_text=True)
    for modal in ("photo-modal", "name-modal", "currency-modal", "heir-modal", "password-modal", "email-modal", "flags-modal"):
        assert f'data-open="{modal}"' in page and f'<dialog id="{modal}"' in page, modal
    shown = page.split('<dialog id="photo-modal"')[0]
    assert 'name="name"' not in shown and 'name="email"' not in shown      # nothing to type until Change is pressed
    assert person.email in shown                                            # what is saved: shown


def test_one_good_day_is_not_the_monthly_pace_of_the_goal(app, person):
    """A salary today: the goal's pace is that salary over a month (≈ 780), not 30 × it (≈ 23,700 a month)."""
    from app.models import PersonalTransaction
    from app.models.personal.finance import TransactionType
    from app.routes.personal.dashboard.services import summary

    acct = cash(person)
    db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=date.today(), amount=800,
                                       type=TransactionType.INCOME, category="Salary", note="Pay"))
    db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=date.today(), amount=-20,
                                       type=TransactionType.EXPENSE, category="Transport", note="Ticket"))
    db.session.commit()
    from app.utils.currency import to_base
    s = summary(person)
    assert s["pace_months"] == 0 and s["monthly"] == pytest.approx(to_base(780, acct.currency) / 30 * 30.44)


def test_today_is_the_persons_own_day(app, person):
    """8:15 PM on 19 Dec in Edmonton is already 20 Dec in UTC: an entry dated 20 Dec is still tomorrow (upcoming)."""
    from datetime import datetime, timezone

    from app.utils.timezones import personal_today

    late = datetime(2026, 12, 20, 3, 15, tzinfo=timezone.utc)
    person.timezone = "America/Edmonton"
    assert personal_today(person, now=late) == date(2026, 12, 19)
    person.timezone = "Africa/Kigali"
    assert personal_today(person, now=late) == date(2026, 12, 20)
    person.timezone_chosen = "Europe/London"                                    # one they chose wins
    assert personal_today(person, now=late) == date(2026, 12, 20)
    person.timezone_chosen, person.timezone = None, "Nowhere/Atlantis"
    assert personal_today(person, now=late) == late.astimezone().date()        # unknown: the server's own day


def test_the_browser_tells_the_time_zone(app, client, person, signed_in):
    client.set_cookie("cw_tz", "America/Edmonton")
    client.get(f"/{person.username}/dashboard")
    assert db.session.get(type(person), person.id).timezone == "America/Edmonton"
    client.set_cookie("cw_tz", "<script>")                                        # never anything but a real zone
    client.get(f"/{person.username}/dashboard")
    assert db.session.get(type(person), person.id).timezone == "America/Edmonton"


def test_a_person_may_choose_a_time_zone_or_follow_the_browser(app, client, person, signed_in):
    client.set_cookie("cw_tz", "America/Edmonton")
    page = client.get(f"/{person.username}/settings").get_data(as_text=True)
    assert 'data-open="timezone-modal"' in page and "America/Edmonton" in page
    client.post(f"/{person.username}/settings/timezone", data={"timezone": "Europe/Paris"})
    me = db.session.get(type(person), person.id)
    assert (me.timezone_chosen, me.zone) == ("Europe/Paris", "Europe/Paris")
    client.post(f"/{person.username}/settings/timezone", data={"timezone": ""})               # back to automatic
    me = db.session.get(type(person), person.id)
    assert (me.timezone_chosen, me.zone) == (None, "America/Edmonton")


def test_the_pace_counts_a_monthly_salary_once_a_month(app, person):
    """Three months of a 2,000 salary and 1,500 of spending: 500 a month (whole months, never 3 paydays in 63 days)."""
    from app.models import PersonalTransaction
    from app.models.personal.finance import TransactionType
    from app.routes.personal.goals.plan import monthly_with_span
    from app.utils.currency import to_base

    acct = cash(person)
    today = date.today()
    for back in (1, 2, 3):                                   # the 15th of each of the last 3 months
        y, m = today.year, today.month - back
        while m < 1:
            y, m = y - 1, m + 12
        day = date(y, m, 15)
        db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=day, amount=2000,
                                           type=TransactionType.INCOME, category="Salary", note="Pay"))
        db.session.add(PersonalTransaction(user_id=person.id, account_id=acct.id, date=day, amount=-1500,
                                           type=TransactionType.EXPENSE, category="Food & Dining", note="Food"))
    db.session.commit()
    income, spend, months = monthly_with_span(person)
    assert months == 3 and income == pytest.approx(to_base(2000, acct.currency))
    assert spend == {"Food & Dining": pytest.approx(to_base(1500, acct.currency))}
