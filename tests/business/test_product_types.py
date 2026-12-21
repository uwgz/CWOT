"""Product types (Settings → Receipts and tax): every new product has one; a tax-exempt type sells without VAT, the
others with the default VAT inside the price; a tick changed later re-taxes that type's products."""
from app.extensions import db
from app.models import Business, Product, ProductType, TaxRate
from tests.business.test_stock import purchase

B = "/kigaliretail"


def registered(client):
    client.post(B + "/settings/receipts", data={"country": "RW", "vat_registered": "1", "receipt_footer": ""})   # VAT 18%


def test_a_new_product_needs_a_type(client, make_user, sign_in):
    make_user()
    sign_in()
    data = purchase()
    del data["product_type"]
    res = client.post(B + "/stock/buy", data=data)
    assert res.status_code == 422 and "Select a product type" in res.get_data(as_text=True) and Product.query.count() == 0
    # no "new type" while buying: administrators add types in Settings
    res = client.post(B + "/stock/buy", data=purchase(product_type="new", new_type="Bakery"))
    assert res.status_code == 422 and ProductType.query.filter_by(name="Bakery").count() == 0


def test_the_type_decides_the_vat_inside_the_first_price(client, make_user, sign_in):
    make_user()
    sign_in()
    registered(client)
    client.post(B + "/settings/product-types", data={"name": "Fresh vegetables", "tax_exempt": "1"})
    veg = ProductType.query.filter_by(name="Fresh vegetables").one()
    client.post(B + "/stock/buy", data=purchase(name="Tomatoes 10kg", unit_cost="1000", product_type=str(veg.id)))
    client.post(B + "/settings/product-types", data={"name": "Household"})
    household = ProductType.query.filter_by(name="Household").one()
    client.post(B + "/stock/buy", data=purchase(name="Soap", unit_cost="1000", product_type=str(household.id)))
    tomatoes, soap = (Product.query.filter_by(name=n).one() for n in ("Tomatoes 10kg", "Soap"))
    exempt = TaxRate.query.filter(TaxRate.rate_bp.is_(None)).one()
    vat = TaxRate.query.filter_by(is_default=True).one()
    # cost + 25% = 1,250; with 18% VAT inside: 1,475 → tidied to 1,500. Exempt: 1,250
    assert (tomatoes.selling_price, tomatoes.tax_rate_id) == (1250, exempt.id)
    assert (soap.selling_price, soap.tax_rate_id) == (1500, vat.id)
    assert not household.tax_exempt                                     # not ticked: with VAT

    # ticking it in Settings: its products sell without VAT from now on
    client.post(B + "/settings/product-types", data={"id": str(household.id), "action": "exempt", "tax_exempt": "1"})
    db.session.refresh(soap)
    assert soap.tax_rate_id == exempt.id
    # a type with products can't be removed
    res = client.post(B + "/settings/product-types", data={"id": str(household.id), "action": "delete"}, follow_redirects=True)
    assert "give them another type first" in res.get_data(as_text=True) and db.session.get(ProductType, household.id)


def test_not_registered_no_vat_and_rwandas_list_on_request(client, make_user, sign_in):
    user = make_user()
    sign_in()
    client.post(B + "/stock/buy", data=purchase(unit_cost="1000"))
    rice = Product.query.one()
    assert (rice.selling_price, rice.tax_rate_id) == (1250, None) and rice.type.name == "General goods"
    db.session.get(Business, user.business_id).country = "RW"
    db.session.commit()
    page = client.get(B + "/settings/").get_data(as_text=True)
    assert "Product types" in page and "list" in page
    client.post(B + "/settings/product-types", data={"action": "starter"})
    names = {t.name: t.tax_exempt for t in ProductType.query if t.note}    # (the list's types have a note)
    assert names["Medicines and health goods"] and names["Fresh farm and livestock products"]
    assert names["Phones, SIM cards and ICT equipment"] is False and names["Fuel"] is False


def test_only_administrators_change_types(client, make_user, sign_in):
    from app.models import Role

    make_user()
    make_user(username="mgr", role=Role.MANAGER)
    sign_in(username="mgr")
    assert client.post(B + "/settings/product-types", data={"name": "X"}).status_code == 403
    assert client.post(B + "/stock/buy", data=purchase()).status_code == 302          # managers pick one of the list
