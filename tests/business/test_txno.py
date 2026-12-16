"""Transaction numbers (app/utils/txno.py): S-INV, INC, EXP, P-INV, SRL, REN + a number counting up (REN-01)."""
import re
from datetime import date

from app.extensions import db
from app.models import RentalItem, SalaryPayment, Sale, StockMovement, Transaction, TxnCounter
from app.utils import txno
from tests.business.test_finance import add_employee, money, salary
from tests.business.test_rentals import item_data, money_data
from tests.business.test_stock import purchase

NUMBER = r"{}-\d{{2,}}"


def is_no(value, prefix):
    return bool(value and re.fullmatch(NUMBER.format(prefix), value))


def test_every_record_gets_a_number_and_linked_entries_share_it(client, make_user, sign_in):
    boss = make_user()
    sign_in()
    client.post("/kigaliretail/stock/buy", data=purchase(quantity="10"))
    buy = StockMovement.query.filter_by(kind="purchase").one()
    assert buy.txn_no == "P-INV-01"
    assert Transaction.query.filter_by(source="stock_movement").one().txn_no == buy.txn_no

    rice = buy.product
    client.post("/kigaliretail/sales/new", data={"customer": "Walk-in", "sold_on": date.today().isoformat(),
                                                 "payment": "paid", "notes": "Cash", "item_product": rice.id,
                                                 "item_qty": 2, "item_price": 46000})
    sale = Sale.query.one()
    assert sale.txn_no == "S-INV-01" and sale.invoice_no == sale.txn_no and sale.ref == sale.txn_no
    tx = Transaction.query.filter_by(source="sale").one()
    assert tx.txn_no == sale.txn_no and tx.description == f"Sale {sale.txn_no}"
    assert StockMovement.query.filter_by(kind="sale").one().txn_no is None       # part of the sale: SAL is enough

    client.post("/kigaliretail/finance/income", data=money("income", category="Other"))
    client.post("/kigaliretail/finance/expense", data=money("expense"))
    assert is_no(Transaction.query.filter_by(source="manual", kind="income").one().txn_no, "INC")
    assert is_no(Transaction.query.filter_by(source="manual", kind="expense").one().txn_no, "EXP")

    client.post("/kigaliretail/finance/salary", data=salary(add_employee(boss)))
    pay = SalaryPayment.query.one()
    assert is_no(pay.txn_no, "SRL") and db.session.get(Transaction, pay.transaction_id).txn_no == pay.txn_no

    client.post("/kigaliretail/stock/rentals", data=item_data())
    item = RentalItem.query.one()
    client.post("/kigaliretail/finance/rental", data=money_data(item))
    for t in Transaction.query.filter(Transaction.source.in_(("rental", "rental_purchase"))):
        assert is_no(t.txn_no, "REN")

    numbers = [t.txn_no for t in Transaction.query.filter(Transaction.source != "sale_payment")]
    assert len(numbers) == len(set(numbers))                                     # no two alike

    page = client.get("/kigaliretail/finance/").get_data(as_text=True)
    assert sale.txn_no in page and pay.txn_no in page
    assert sale.txn_no in client.get(f"/kigaliretail/finance/?q={sale.txn_no.lower()}").get_data(as_text=True)
    assert buy.txn_no in client.get("/kigaliretail/stock/").get_data(as_text=True)


def test_numbers_count_up_and_a_deleted_number_is_never_reused(client, make_user, sign_in):
    boss = make_user()
    sign_in()
    for _ in range(2):
        client.post("/kigaliretail/finance/expense", data=money("expense"))
    first, second = Transaction.query.order_by(Transaction.id).all()
    assert (first.txn_no, second.txn_no) == ("EXP-01", "EXP-02")
    assert client.post(f"/kigaliretail/finance/entries/{second.id}/delete").status_code == 302
    client.post("/kigaliretail/finance/expense", data=money("expense"))
    assert Transaction.query.order_by(Transaction.id.desc()).first().txn_no == "EXP-03"   # 02 stays unused
    client.post("/kigaliretail/finance/income", data=money("income", category="Other"))
    assert Transaction.query.filter_by(kind="income").one().txn_no == "INC-01"           # each kind counts alone
    counter = TxnCounter.query.filter_by(business_id=boss.business_id, prefix="EXP").one()
    counter.last = 99
    db.session.commit()
    client.post("/kigaliretail/finance/expense", data=money("expense"))
    assert Transaction.query.order_by(Transaction.id.desc()).first().txn_no == "EXP-100"     # then 3 digits
