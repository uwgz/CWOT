"""Currencies with cents (USD, KES, EUR …): amounts are typed with decimals and kept as whole cents.
RWF has no cents: whole amounts only, stored as they are."""
from datetime import date

from app.extensions import db
from app.models import Business, Employee, Product, SalaryPayment, Sale, StockMovement, Transaction
from app.utils.money import AmountError, fmt, parse, short
from tests.business.test_finance import money
from tests.business.test_sales import add_product, sale_data
from tests.business.test_stock import purchase


def dollars(user):
    business = db.session.get(Business, user.business_id)
    business.currency = "USD"
    db.session.commit()
    return business


def test_the_money_helpers():
    assert parse("1,250.5", "USD") == 125050 and parse("46,000", "RWF") == 46000 and parse("46000.00", "RWF") == 46000
    assert fmt(125050, "USD") == "1,250.50" and fmt(125050, "USD", True) == "1,250.50 USD" and fmt(46000, "RWF") == "46,000"
    assert short(281_000_000, "USD") == "2.81M" and short(2_810_000, "RWF") == "2.81M" and short(999, "USD") == "9.99"
    for text, currency in (("12.5", "RWF"), ("1.234", "USD"), ("abc", "USD"), ("", "USD"), ("1e20", "USD")):
        try:
            parse(text, currency)
        except AmountError:
            continue
        raise AssertionError(f"{text!r} in {currency} should be refused")


def test_buying_stock_with_cents(client, make_user, sign_in):
    user = make_user()
    dollars(user)
    sign_in()
    res = client.post("/kigaliretail/stock/buy", data=purchase(name="Coffee 1kg", quantity="4", unit_cost="12.50"))
    assert res.status_code == 302
    movement = StockMovement.query.filter_by(kind="purchase").one()
    assert movement.unit_cost == 1250 and movement.total_cost == 5000
    assert Transaction.query.one().amount == 5000
    page = client.get("/kigaliretail/stock/").data
    assert b"12.50" in page and b"50.00" in page
    assert b'"cost": 12.5' in page                                     # the buy pop-up gets 12.5, not 1250
    assert b'step="0.01"' in page


def test_selling_with_cents(client, make_user, sign_in):
    user = make_user()
    dollars(user)
    coffee = add_product(user, name="Coffee 1kg", qty=10, price=1999, cost=1250)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(coffee.id, 3, "19.99")]), follow_redirects=True)
    assert Sale.query.one().total == 5997
    assert b"59.97 USD" in res.data                                    # "Sale INV-00001 saved — 59.97 USD."
    assert Transaction.query.one().amount == 5997
    res = client.post("/kigaliretail/sales/new", data=sale_data([(coffee.id, 1, "19.999")]))
    assert res.status_code == 422 and b"at most 2 decimals" in res.data


def test_rwf_has_no_cents(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=10)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, "46000.5")]))
    assert res.status_code == 422 and b"whole-number quantity and price" in res.data
    res = client.post("/kigaliretail/finance/expense", data=money("expense", amount="1200.50"))
    assert res.status_code == 422 and b"RWF amounts have no decimals" in res.data
    assert client.post("/kigaliretail/finance/expense", data=money("expense", amount="85,000")).status_code == 302
    assert Transaction.query.one().amount == 85000


def test_money_entries_and_prices_with_cents(client, make_user, sign_in):
    user = make_user()
    dollars(user)
    rice = add_product(user, qty=10, price=4600, cost=3800)
    sign_in()
    assert client.post("/kigaliretail/finance/expense", data=money("expense", amount="1,234.56")).status_code == 302
    assert Transaction.query.one().amount == 123456
    assert b"1,234.56" in client.get("/kigaliretail/finance/").data
    assert client.post(f"/kigaliretail/stock/{rice.ref}/price", data={"selling_price": "49.5"}).status_code == 302
    assert db.session.get(Product, rice.id).selling_price == 4950


def test_salary_with_cents(client, make_user, sign_in):
    user = make_user()
    dollars(user)
    e = Employee(business_id=user.business_id, first_name="Marie", last_name="Uwera", job_title="Cashier", salary=85075)
    db.session.add(e)
    db.session.commit()
    sign_in()
    period = date.today().strftime("%Y-%m")
    res = client.post("/kigaliretail/finance/salary", data={"employee_id": e.id, "period": period,
                                                            "paid_on": date.today().isoformat(), "bonus": "24.25"})
    assert res.status_code == 302
    payment = SalaryPayment.query.one()
    assert payment.basic == 85075 and payment.bonus == 2425 and payment.net == 87500
    assert b"875.00" in client.get("/kigaliretail/finance/?kind=salary&period=all").data
