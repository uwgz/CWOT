"""Two people working at the same moment (app/utils/locks.py and the handler in app/__init__.py): nothing half
saved, a clear message, never an error page."""
from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.models import Product, Sale
from app.routes.business.sales import services as sales
from app.routes.business.stock.services import StockError
from tests.business.test_sales import add_product, sale_data

B = "/kigaliretail"


def test_a_clash_says_try_again_instead_of_an_error_page(client, make_user, sign_in, monkeypatch):
    user = make_user()
    rice = add_product(user)
    sign_in()

    def clash(*args, **kwargs):
        raise OperationalError("UPDATE products", {}, Exception("deadlock detected"))

    monkeypatch.setattr("app.routes.business.sales.routes.record_sale", clash)
    res = client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 46000)]),
                      headers={"Referer": "http://localhost/kigaliretail/sales/"})
    assert res.status_code == 303 and res.headers["Location"].endswith("/kigaliretail/sales/")
    page = client.get(B + "/sales/").get_data(as_text=True)
    assert "at the same moment, so nothing was saved" in page
    assert Sale.query.count() == 0 and db.session.get(Product, rice.id).quantity == 50


def test_any_other_database_error_is_still_an_error(client, make_user, sign_in, monkeypatch):
    user = make_user()
    rice = add_product(user)
    sign_in()

    def broken(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))

    monkeypatch.setattr("app.routes.business.sales.routes.record_sale", broken)
    assert client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 46000)])).status_code == 500


def test_an_order_deleted_by_someone_else_is_not_changed(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    sale = Sale.query.one()
    db.session.delete(sale)
    db.session.flush()
    try:
        sales.lock_sale(sale)
    except sales.SaleError as e:
        assert "Someone just deleted this order" in str(e)
    else:
        raise AssertionError("a deleted order was locked")
    db.session.rollback()


def test_the_same_new_product_added_twice_at_once(app, make_user, monkeypatch):
    """Both checked the name before either saved: the second one is told, and the first one is kept."""
    from app.routes.business.stock import services as stock

    user = make_user()
    stock.create_product(user.business_id, "Cement 50kg", 10, 9000)
    db.session.commit()
    monkeypatch.setattr(stock, "find_product_by_name", lambda *a, **k: None)     # (the other one's check came first)
    try:
        stock.create_product(user.business_id, "Cement 50kg", 5, 9000)
    except StockError as e:
        assert "was just added by someone else" in str(e)
    else:
        raise AssertionError("the same product was added twice")
    db.session.commit()
    assert Product.query.filter_by(name="Cement 50kg").count() == 1
