"""Rentals: items on the Stock page (managers), their rent and expenses recorded in Finance, and break-even."""
from datetime import date, timedelta

from app.extensions import db
from app.models import Notification, RentalItem, Role, Transaction
from app.routes.business.rentals.services import numbers

STOCK = "/kigaliretail/stock/"
FINANCE = "/kigaliretail/finance/"


def item_data(**overrides):
    data = {"item_id": "", "name": "Plastic chairs", "quantity": "100", "rate": "500", "rate_unit": "day",
            "cost": "600000", "acquired_on": date.today().isoformat(), "note": "White plastic"}
    data.update(overrides)
    return {f"item-{k}": v for k, v in data.items() if v is not None}


def money_data(item, kind="income", **overrides):
    data = {"item_id": str(item.id), "kind": kind, "amount": "50000", "category": "Repairs & maintenance",
            "occurred_on": date.today().isoformat(), "note": "50 chairs × 2 days"}
    data.update(overrides)
    return {f"rental-{k}": v for k, v in data.items()}


def chairs():
    return RentalItem.query.filter_by(name="Plastic chairs").one()


def test_add_a_rental_in_stock_and_its_purchase_goes_to_finance(client, make_user, sign_in):
    make_user()
    sign_in()
    assert client.post(STOCK + "rentals", data=item_data()).status_code == 302
    item = chairs()
    assert item.rate == 500 and item.rate_unit == "day" and item.cost == 600000 and item.rate_label == "per item per day"
    buy = Transaction.query.filter_by(source="rental_purchase", source_id=item.id).one()
    assert buy.kind == "property" and buy.category == "Rental property" and buy.amount == 600000   # not an expense
    assert buy.txn_no.startswith("REN-") and item.useful_months == 36 and buy.useful_months == 36
    # the payment is always recorded (no checkbox), and the note is required
    client.post(STOCK + "rentals", data=item_data(name="Tent", quantity="1", rate="80000", rate_unit="fixed",
                                                  cost="1200000", paid_now=None))
    tent = RentalItem.query.filter_by(name="Tent").one()
    assert Transaction.query.filter_by(source="rental_purchase", source_id=tent.id).count() == 1
    res = client.post(STOCK + "rentals", data=item_data(name="Car", note=""))
    assert res.status_code == 422 and RentalItem.query.filter_by(name="Car").count() == 0
    page = client.get(STOCK).get_data(as_text=True)
    assert 'id="rentals"' in page and "Plastic chairs" in page and "per rental" in page and "Rental property" in page
    assert "Rental" in client.get(FINANCE).get_data(as_text=True)


def test_rent_and_expenses_from_finance_reach_break_even(client, make_user, sign_in):
    boss = make_user()
    sign_in()
    client.post(STOCK + "rentals", data=item_data(cost="100000"))
    item = chairs()
    assert client.post(FINANCE + "rental", data=money_data(item)).status_code == 302
    rent = Transaction.query.filter_by(source="rental", kind="income").one()
    assert rent.category == "Rental income" and rent.amount == 50000
    assert rent.description == "Rent: Plastic chairs — 50 chairs × 2 days"
    client.post(FINANCE + "rental", data=money_data(item, "expense", amount="20000", note="Fixed 10 chairs"))
    cost = Transaction.query.filter_by(source="rental", kind="expense").one()
    assert cost.category == "Repairs & maintenance" and cost.description == "Plastic chairs: Fixed 10 chairs"
    n = numbers(item)
    assert (n["income"], n["expenses"], n["net"], n["paid_pct"], n["missing"]) == (50000, 20000, 30000, 30, 70000)
    assert not n["paid_back"] and chairs().breakeven_on is None

    client.post(FINANCE + "rental", data=money_data(item, amount="70000"))   # 120,000 − 20,000 = the cost
    assert chairs().breakeven_on == date.today()
    note = Notification.query.filter_by(kind="rental", user_id=boss.id).one()
    assert note.title == "Plastic chairs has paid for itself"
    assert "Paid for itself" in client.get(STOCK).get_data(as_text=True)

    # deleting that rent in Finance puts it back below its cost
    last = Transaction.query.filter_by(source="rental", amount=70000).one()
    assert client.post(f"{FINANCE}entries/{last.id}/delete").status_code == 302
    assert chairs().breakeven_on is None


def test_editing_a_rental_entry_in_finance_moves_break_even(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=item_data(cost="100000"))
    client.post(FINANCE + "rental", data=money_data(chairs()))
    rent = Transaction.query.filter_by(source="rental").one()
    res = client.post(f"{FINANCE}entries/{rent.id}/edit",
                      data={"edit-amount": "100000", "edit-occurred_on": date.today().isoformat(), "edit-category": "Rental income",
                            "edit-party": "", "edit-description": rent.description})
    assert res.status_code == 302 and db.session.get(Transaction, rent.id).amount == 100000
    assert chairs().breakeven_on == date.today()


def test_estimate_from_the_monthly_pace():
    item = RentalItem(name="Car", quantity=1, rate=50000, rate_unit="day", cost=6000000, acquired_on=date(2026, 1, 10))
    txs = [Transaction(kind="income", amount=1000000, occurred_on=date(2026, 2, 1)),
           Transaction(kind="income", amount=1100000, occurred_on=date(2026, 3, 1)),
           Transaction(kind="expense", amount=100000, occurred_on=date(2026, 3, 5))]
    n = numbers(item, txs, today=date(2026, 3, 15))
    # 2,000,000 earned in 2 months → 1,000,000 a month; 4,000,000 still to earn → 4 more months
    assert n["net"] == 2000000 and n["per_month"] == 1000000 and n["missing"] == 4000000
    assert n["estimate"] == "2026-07" and n["paid_pct"] == 33


def test_rental_money_is_checked(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=item_data())
    item = chairs()
    res = client.post(FINANCE + "rental", data=money_data(item, occurred_on=(date.today() + timedelta(days=2)).isoformat()))
    assert res.status_code == 422
    res = client.post(FINANCE + "rental", data=money_data(item, item_id=""))
    assert res.status_code == 422 and b"Choose the item" in res.data
    res = client.post(FINANCE + "rental", data=money_data(item, amount="0"))
    assert res.status_code == 422
    res = client.post(FINANCE + "rental", data=money_data(item, note=""))   # every box is needed
    assert res.status_code == 422 and b"Add a short note" in res.data
    res = client.post(STOCK + "rentals", data=item_data(quantity="5"))
    assert res.status_code == 422 and b"already have property called" in res.data
    assert Transaction.query.filter_by(source="rental").count() == 0


def test_editing_the_cost_updates_the_purchase(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=item_data())
    item = chairs()
    client.post(STOCK + "rentals", data=item_data(item_id=str(item.id), cost="650000", rate="600"))
    assert chairs().rate == 600
    assert Transaction.query.filter_by(source="rental_purchase", source_id=item.id).one().amount == 650000


def test_stop_and_delete(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(STOCK + "rentals", data=item_data())
    item = chairs()
    client.post(FINANCE + "rental", data=money_data(item))
    client.post(f"{STOCK}rentals/{item.id}/delete")
    assert RentalItem.query.count() == 1                                    # it has rent: kept
    client.post(f"{STOCK}rentals/{item.id}/active")
    assert not chairs().is_active
    res = client.post(FINANCE + "rental", data=money_data(item))
    assert res.status_code == 422 and b"isn&#39;t rented out any more" in res.data
    assert client.post(FINANCE + "rental", data=money_data(item, "expense", amount="5000")).status_code == 302
    for tx in Transaction.query.filter_by(source="rental").all():
        client.post(f"{FINANCE}entries/{tx.id}/delete")
    client.post(f"{STOCK}rentals/{item.id}/delete")
    assert RentalItem.query.count() == 0 and Transaction.query.filter(Transaction.source.like("rental%")).count() == 0


def test_who_can_do_what(client, make_user, sign_in):
    make_user()
    make_user(username="aline.m", role=Role.MANAGER, name="Aline M")
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in()
    client.post(STOCK + "rentals", data=item_data())
    item = chairs()
    client.post("/firm/logout")

    sign_in(username="aline.m")                                             # managers: the items
    assert client.post(STOCK + "rentals", data=item_data(name="Tables")).status_code == 302
    assert client.post(FINANCE + "rental", data=money_data(item)).status_code == 302   # managers record rental money
    client.post("/firm/logout")

    sign_in(username="marie.u")                                             # staff: see the table only
    page = client.get(STOCK).get_data(as_text=True)
    assert "Plastic chairs" in page and 'data-open-modal="rentalModal"' not in page
    assert client.post(STOCK + "rentals", data=item_data(name="Tents")).status_code == 403
    assert client.post(f"{STOCK}rentals/{item.id}/active").status_code == 403


def test_rentals_belong_to_one_business(client, make_user, sign_in):
    make_user()
    other = make_user(business="Kigali Agro", username="eric.k", name="Eric K")
    theirs = RentalItem(business_id=other.business_id, name="Tractor", quantity=1, rate=100, rate_unit="day", cost=0,
                        acquired_on=date.today())
    db.session.add(theirs)
    db.session.commit()
    sign_in()
    assert b"Tractor" not in client.get(STOCK).data
    assert client.post(FINANCE + "rental", data=money_data(theirs)).status_code == 422   # not in the list
    assert client.post(f"{STOCK}rentals/{theirs.id}/delete").status_code == 404
    assert Transaction.query.filter_by(source="rental").count() == 0
