"""Receipts and tax: Settings → Receipts and tax, the tax inside each sale line, and the printable receipt."""
from app.extensions import db
from app.models import Business, Product, Role, Sale, TaxRate
from app.utils import taxes
from tests.business.test_sales import add_product, sale_data


def test_the_tax_is_inside_the_price():
    assert taxes.inside(11800, 1800) == 1800
    assert taxes.inside(54000, 1800) == 8237           # 8,237.29
    assert taxes.inside(100, 1800) == 15               # 15.25
    assert taxes.inside(5000, None) == 0 and taxes.inside(5000, 0) == 0
    assert taxes.rate_text(1800) == "18%" and taxes.rate_text(750) == "7.5%" and taxes.rate_text(None) == "Exempt"
    assert taxes.parse_rate("18") == 1800 and taxes.parse_rate("7,5%") == 750
    for bad in ("abc", "-1", "101", "1.234"):
        try:
            taxes.parse_rate(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_not_registered_no_tax_on_sales(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 46000)]))
    sale = Sale.query.one()
    assert sale.items[0].tax_name is None and sale.tax_total == 0 and sale.taxes == []
    page = client.get(f"/kigaliretail/sales/{sale.ref}/receipt").get_data(as_text=True)
    assert "RECEIPT" in page and "92,000" in page and "Total tax" not in page


def test_registering_for_vat_adds_the_countrys_rates_and_sales_keep_their_tax(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, price=11800)
    tank = add_product(user, name="Water tank 1000L", qty=5, price=165000)
    sign_in()
    res = client.post("/kigaliretail/settings/receipts", data={"country": "RW", "vat_registered": "1", "receipt_footer": "Murakoze!"})
    assert res.status_code == 302
    business = db.session.get(Business, user.business_id)
    assert business.vat_registered and business.country == "RW" and business.receipt_footer == "Murakoze!"
    rates = TaxRate.query.order_by(TaxRate.position).all()
    assert [(r.code, r.name, r.rate_bp, r.is_default) for r in rates] == [
        ("B", "VAT", 1800, True), ("C", "Zero-rated", 0, False), ("A", "Exempt", None, False)]
    exempt = rates[2]
    # the tank is exempt (Stock → Price)
    client.post(f"/kigaliretail/stock/{tank.ref}/price", data={"selling_price": "165000", "tax_rate": str(exempt.id)})
    db.session.refresh(tank)
    assert tank.tax_rate_id == exempt.id

    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 11800), (tank.id, 1, 165000)]))
    sale = Sale.query.one()
    by_name = {i.product_name: i for i in sale.items}
    assert (by_name["Rice 50kg"].tax_code, by_name["Rice 50kg"].tax_rate_bp, by_name["Rice 50kg"].tax_amount) == ("B", 1800, 3600)
    assert (by_name["Water tank 1000L"].tax_code, by_name["Water tank 1000L"].tax_amount) == ("A", 0)
    assert sale.total == 2 * 11800 + 165000 and sale.tax_total == 3600      # the total doesn't change: tax is inside

    # changing the rate later doesn't change the sale
    client.post("/kigaliretail/settings/taxes", data={"id": str(rates[0].id), "code": "B", "name": "VAT", "rate": "20"})
    db.session.refresh(rates[0])
    assert rates[0].rate_bp == 2000
    db.session.expire_all()
    assert Sale.query.one().tax_total == 3600

    page = client.get(f"/kigaliretail/sales/{sale.ref}/receipt?paper=a4").get_data(as_text=True)
    assert "Total tax" in page and "3,600" in page and "Murakoze!" in page and "not an EBM tax invoice" in page


def test_after_a_sale_the_receipt_pops_up_once(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    res = client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]), follow_redirects=True)
    sale = Sale.query.one()
    html = res.get_data(as_text=True)
    assert 'id="receiptModal"' in html and f"/kigaliretail/sales/{sale.ref}/receipt?paper=80" in html
    again = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert f'src="/kigaliretail/sales/{sale.ref}/receipt' not in again           # only right after the sale
    assert f"/kigaliretail/sales/{sale.ref}/receipt" in again                    # …but the printer button is there


def test_tax_rates_add_default_and_remove(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post("/kigaliretail/settings/receipts", data={"country": "KE", "vat_registered": "1"})
    assert [r.rate_bp for r in TaxRate.query.order_by(TaxRate.position)] == [1600, 0, None]
    client.post("/kigaliretail/settings/taxes", data={"code": "T", "name": "Tourism levy", "rate": "2"})
    levy = TaxRate.query.filter_by(name="Tourism levy").one()
    assert levy.rate_bp == 200 and not levy.is_default
    client.post("/kigaliretail/settings/taxes", data={"id": str(levy.id), "action": "default"})
    assert [r.name for r in TaxRate.query.filter_by(is_default=True)] == ["Tourism levy"]
    rice = add_product(user)
    rice.tax_rate_id = levy.id
    db.session.commit()
    client.post("/kigaliretail/settings/taxes", data={"id": str(levy.id), "action": "delete"})
    assert TaxRate.query.filter_by(name="Tourism levy").count() == 0
    assert db.session.get(Product, rice.id).tax_rate_id is None
    assert TaxRate.query.filter_by(is_default=True).count() == 1          # another one became the default
    res = client.post("/kigaliretail/settings/taxes", data={"code": "X", "name": "Bad", "rate": "150"}, follow_redirects=True)
    assert b"between 0 and 100" in res.data


def test_only_administrators_change_tax_and_staff_print_receipts(client, make_user, sign_in):
    make_user()
    staff = make_user(username="sam.k", role=Role.STAFF)
    rice = add_product(staff)
    sign_in(username="sam.k")
    assert client.post("/kigaliretail/settings/receipts", data={"country": "RW", "vat_registered": "1"}).status_code in (302, 403)
    assert not db.session.get(Business, staff.business_id).vat_registered
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    sale = Sale.query.one()
    assert client.get(f"/kigaliretail/sales/{sale.ref}/receipt").status_code == 200


def test_another_businesss_receipt_is_not_found(client, make_user, sign_in):
    other = make_user(business="One Transport LTD", username="jean.h")
    rice = add_product(other)
    db.session.add(Sale(business_id=other.business_id, number=1, txn_no="S-INV-01", customer_name="Jean Habimana", total=46000))
    db.session.commit()
    make_user()
    sign_in()
    assert client.get("/kigaliretail/sales/S-INV-01/receipt").status_code == 404
    assert rice                                       # (the other business's product, untouched)


def test_the_desktop_app_gets_the_receipt_after_a_sale(client, make_user):
    from datetime import date

    from tests.test_api import api_sign_in, get
    from tests.test_api_pages import post

    user = make_user()
    rice = add_product(user)
    token = api_sign_in(client)
    res = post(client, "/sales", token, {"customer": "Jean Habimana", "date": date.today().isoformat(), "notes": "Cash",
                                         "payment": "paid", "lines": [{"product_id": rice.id, "quantity": 2, "unit_price": 46000}]})
    ref = res.get_json()["ref"]
    assert ref == Sale.query.one().ref
    page = get(client, f"/sales/{ref}/receipt?paper=58", token)
    assert page.status_code == 200 and page.content_type.startswith("text/html")
    assert "RECEIPT" in page.get_data(as_text=True) and "92,000" in page.get_data(as_text=True)


def test_the_receipt_may_be_shown_inside_our_own_pop_up(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user)
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    res = client.get(f"/kigaliretail/sales/{Sale.query.one().ref}/receipt")
    assert res.headers["X-Frame-Options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in res.headers["Content-Security-Policy"]
    assert client.get("/kigaliretail/sales/").headers["X-Frame-Options"] == "DENY"        # every other page: never framed


def test_profit_and_loss_shows_the_tax_inside_the_sales(client, make_user, sign_in):
    """Every price includes its tax: the P&L says how much of the sales is tax collected for the tax office."""
    from app.routes.business.finance.profit import profit_summary

    user = make_user()
    rice = add_product(user, price=11800)
    sign_in()
    client.post("/kigaliretail/settings/receipts", data={"country": "RW", "vat_registered": "1"})
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 2, 11800)]))
    p = profit_summary(user.business_id)
    assert p["sales"] == 23_600 and p["tax_inside"] == 3_600
    assert "of which tax" in client.get("/kigaliretail/finance/").get_data(as_text=True)
