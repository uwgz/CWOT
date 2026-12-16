"""⋮ › Proof on orders, purchases and transactions; an order's receipt prints during its first 24 hours only."""
from datetime import timedelta
from io import BytesIO

from app.extensions import db
from app.models import Proof, Role, Sale, StockMovement, Transaction
from app.models.mixins import utcnow
from tests.business.test_documents import PDF
from tests.business.test_stock import purchase
from tests.business.test_sales import add_product, sale_data

B = "/kigaliretail"


def add(client, kind, record_id, content=PDF, name="invoice.pdf"):
    return client.post(f"{B}/proofs/{kind}/{record_id}", content_type="multipart/form-data",
                       data={"file": (BytesIO(content), name)})


def test_proof_on_an_order_a_purchase_and_a_transaction(client, make_user, sign_in):
    admin = make_user()
    make_user(username="kevin.n", role=Role.STAFF, name="Kevin N")
    rice = add_product(admin)
    sign_in()
    client.post(f"{B}/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    client.post(f"{B}/stock/buy", data=purchase(name="Beans 25kg"))        # a new product (Rice 50kg is there already)
    sale, move = Sale.query.one(), StockMovement.query.filter_by(kind="purchase").first()
    tx = Transaction.query.first()

    listed = client.get(f"{B}/proofs/order/{sale.id}").get_json()
    assert listed["receipt"]["url"].endswith(f"/sales/{sale.ref}/receipt?view=1") and listed["files"] == []
    for kind, rid in (("order", sale.id), ("purchase", move.id), ("transaction", tx.id)):
        answer = add(client, kind, rid).get_json()
        assert answer["ok"] and answer["files"][0]["name"] == "invoice.pdf", kind
    code = Proof.query.filter_by(kind="order").one().code
    assert client.get(f"{B}/proofs/file/{code}").data.startswith(b"%PDF")
    assert not add(client, "order", sale.id, b"MZ not a pdf", "virus.pdf").get_json()["ok"]        # checked by content
    assert not add(client, "order", sale.id, b"a,b\n1,2\n", "list.csv").get_json()["ok"]          # PDF or picture only
    for _ in range(4):
        add(client, "order", sale.id)
    assert not add(client, "order", sale.id).get_json()["ok"]                                     # at most 5
    assert client.get(f"{B}/proofs/order/999").status_code == 404

    client.post("/firm/logout")
    sign_in(username="kevin.n")                         # staff: look and add, not remove; no finance transactions
    assert client.get(f"{B}/proofs/order/{sale.id}").get_json()["can_remove"] is False
    assert client.post(f"{B}/proofs/file/{code}/delete").status_code == 403
    assert client.get(f"{B}/proofs/transaction/{tx.id}").status_code == 403
    assert add(client, "purchase", move.id).get_json()["ok"]


def test_a_receipt_prints_during_the_first_day_only(client, make_user, sign_in):
    admin = make_user()
    rice = add_product(admin)
    sign_in()
    client.post(f"{B}/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    sale = Sale.query.one()
    assert b'onclick="window.print()"' in client.get(f"{B}/sales/{sale.ref}/receipt").data
    sale.created_at = utcnow() - timedelta(hours=25)
    db.session.commit()
    page = client.get(f"{B}/sales/{sale.ref}/receipt").get_data(as_text=True)
    assert 'onclick="window.print()"' not in page and "first 24 hours" in page      # a copy to look at, also for administrators
    assert "Receipts print during the first 24 hours" in client.get(f"{B}/sales/").get_data(as_text=True)
