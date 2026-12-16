"""Branches, stages 2-4: who works where, choosing and switching branch, every page per branch, the All branches
summary, notification links and the desktop app."""
from datetime import date

from app.extensions import db
from app.models import Business, Employee, Notification, Role, Sale, TaxRate, User
from app.utils import branches
from tests.business.test_sales import add_product, sale_data

B = "/kigaliretail"


def company():
    return Business.query.filter_by(username="kigaliretail").one()


def with_branch(make_user):
    """Kigali Retail (main branch, administrator jody.d) with a second branch, Nyamata."""
    admin = make_user()
    branch = branches.create(company(), name="Nyamata", address="Bugesera, Nyamata")
    db.session.commit()
    return admin, branch


def go(client, slug, next_url=None):
    return client.post(B + f"/branch/go/{slug}", data={"next": next_url} if next_url else {})


def test_without_branches_nothing_changes(client, make_user, sign_in):
    make_user()
    res = sign_in()
    page = res.get_data(as_text=True)
    assert res.status_code == 200 and "Which branch?" not in page and "switchBranchModal" not in page


def test_an_administrator_chooses_a_branch_and_each_branch_keeps_its_own_sales(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    rice = add_product(admin)
    res = sign_in()
    assert "Which branch?" in res.get_data(as_text=True)                      # must choose first
    assert client.get(B + "/sales/").headers["Location"].startswith(B + "/branch/choose")

    assert go(client, "nyamata").status_code == 302
    page = client.get(B + "/sales/").get_data(as_text=True)
    assert "switchBranchModal" in page and "</span>nyamata</button>" in page         # the [b] chip
    assert "Rice 50kg" not in page                                            # Nyamata starts empty
    row = User.query.filter_by(business_id=nyamata.id, username="jody.d").one()
    assert row.role == Role.ADMIN and row.person_id == admin.id               # made the first time they went in

    nyamata_rice = add_product(row, name="Rice 50kg", qty=10)
    client.post(B + "/sales/new", data=sale_data([(nyamata_rice.id, 2, 46000)]))
    assert Sale.query.filter_by(business_id=nyamata.id).count() == 1
    assert Sale.query.filter_by(business_id=company().id).count() == 0

    go(client, "main")
    assert "Kigali Fresh Ltd" not in client.get(B + "/sales/").get_data(as_text=True)
    client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    assert Sale.query.filter_by(business_id=company().id).count() == 1
    assert go(client, "nowhere").status_code == 404


def test_staff_of_one_branch_go_straight_in_and_never_see_other_branches(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    sign_in()
    go(client, "nyamata")
    client.post(B + "/employees/new", data={"first_name": "Eric", "last_name": "Mugabo", "email": "eric@example.com",
                                           "phone": "", "job_title": "Cashier", "start_date": date.today().isoformat(),
                                           "salary": "80000", "access": Role.STAFF})
    eric = User.query.filter_by(username="eric.mugabo").one()
    assert eric.business_id == nyamata.id and eric.person_id is None          # his sign-in row is Nyamata's
    eric.set_password("Eric-Pass-123")
    eric.must_change_password = False
    db.session.commit()

    client.post("/firm/logout")
    res = sign_in(username="eric.mugabo", password="Eric-Pass-123")
    page = res.get_data(as_text=True)
    assert res.status_code == 200 and "Which branch?" not in page and "switchBranchModal" not in page
    assert go(client, "main").status_code == 404                              # can't go to another branch


def test_administrators_are_the_companys_a_branch_has_no_administrator_choice(client, make_user, sign_in):
    with_branch(make_user)
    sign_in()
    go(client, "nyamata")
    page = client.get(B + "/employees/").get_data(as_text=True)
    assert 'value="admin"' not in page
    client.post(B + "/employees/new", data={"first_name": "Ann", "last_name": "Uwase", "email": "ann@example.com",
                                           "phone": "", "job_title": "Boss", "start_date": date.today().isoformat(),
                                           "salary": "1", "access": Role.ADMIN})
    assert User.query.filter_by(username="ann.uwase").count() == 0


def test_one_person_manager_in_one_branch_and_staff_in_another(client, make_user, sign_in):
    with_branch(make_user)
    sign_in()
    go(client, "main")
    client.post(B + "/employees/new", data={"first_name": "Jean", "last_name": "Habimana", "email": "jean@example.com",
                                           "phone": "", "job_title": "Store manager", "start_date": date.today().isoformat(),
                                           "salary": "150000", "access": Role.MANAGER})
    jean = User.query.filter_by(username="jean.habimana").one()
    go(client, "nyamata")
    res = client.post(B + "/employees/new", data={"first_name": "Jean", "last_name": "Habimana", "email": "jean@example.com",
                                                 "phone": "", "job_title": "Cashier", "start_date": date.today().isoformat(),
                                                 "salary": "50000", "access": Role.STAFF}, follow_redirects=True)
    assert b"already works in another branch" in res.data
    rows = User.query.filter_by(username="jean.habimana").order_by(User.id).all()
    assert len(rows) == 2 and rows[1].person_id == jean.id and (rows[0].role, rows[1].role) == (Role.MANAGER, Role.STAFF)
    assert Employee.query.filter_by(user_id=rows[1].id).one().job_title == "Cashier"

    jean.set_password("Jean-Pass-123")
    jean.must_change_password = False
    db.session.commit()
    assert rows[1].check_password("Jean-Pass-123")                            # one password for both
    client.post("/firm/logout")
    res = sign_in(username="jean.habimana", password="Jean-Pass-123")
    page = res.get_data(as_text=True)
    assert "Which branch?" in page and "Manager" in page and "Staff" in page
    go(client, "nyamata")
    assert client.get(B + "/finance/").status_code == 403                     # only staff here


def test_a_branch_settings_page_is_its_own_contact_details_only(client, make_user, sign_in):
    with_branch(make_user)
    sign_in()
    go(client, "nyamata")
    page = client.get(B + "/settings/").get_data(as_text=True)
    assert "This branch" in page and 'id="branches"' not in page and 'id="currency"' not in page
    client.post(B + "/settings/details", data={"contact_phone": "+250 788 000 222", "contact_address": "Nyamata market"})
    nyamata = Business.query.filter_by(parent_id=company().id).one()
    assert nyamata.contact_address == "Nyamata market" and company().contact_address is None
    client.post(B + "/settings/colors", data={"bar": "#14213d"})
    assert company().bar_color is None and nyamata.bar_color is None          # the company's: changed in main only


def test_a_branch_uses_the_companys_tax_rates_and_its_own_address_on_receipts(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    sign_in()
    go(client, "main")
    client.post(B + "/settings/receipts", data={"country": "RW", "vat_registered": "1"})
    assert TaxRate.query.filter_by(business_id=company().id).count() == 3
    go(client, "nyamata")
    row = User.query.filter_by(business_id=nyamata.id, username="jody.d").one()
    rice = add_product(row, price=11800)
    client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 11800)]))
    sale = Sale.query.filter_by(business_id=nyamata.id).one()
    assert sale.tax_total == 1800
    page = client.get(B + f"/sales/{sale.ref}/receipt").get_data(as_text=True)
    assert "Bugesera, Nyamata" in page and "1,800" in page


def test_all_branches_summary_for_administrators(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    db.session.add(Sale(business_id=nyamata.id, number=1, txn_no="S-INV-01", customer_name="Jean Habimana", total=30000,
                        sold_on=date.today()))
    db.session.add(Sale(business_id=company().id, number=1, txn_no="S-INV-01", customer_name="Kigali Fresh", total=12000,
                        sold_on=date.today()))
    db.session.commit()
    sign_in()
    go(client, "main")
    page = client.get(B + "/branch/all").get_data(as_text=True)
    assert "Nyamata" in page and "30,000" in page and "12,000" in page and "42,000" in page


def test_a_notification_link_opens_its_branch(client, make_user, sign_in):
    from app.routes.business.notifications.services import notify

    admin, nyamata = with_branch(make_user)
    sign_in()
    go(client, "nyamata")
    row = User.query.filter_by(business_id=nyamata.id, username="jody.d").one()
    go(client, "main")
    notify(nyamata.id, [row], kind="price", key="t1", title="Sold below the price", link=B + "/sales/?price=under")
    db.session.commit()
    link = Notification.query.filter_by(key="t1").one().link
    assert link.endswith("cw_b=nyamata")
    res = client.get(link)
    assert res.status_code == 302 and res.headers["Location"].endswith("/sales/?price=under")
    assert "This branch" in client.get(B + "/settings/").get_data(as_text=True)    # now in Nyamata


def test_an_administrator_who_stops_being_one_loses_the_other_branches(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    make_user(username="ann.k")                                               # another administrator
    sign_in()
    go(client, "nyamata")
    admin.role = Role.MANAGER
    db.session.commit()
    res = client.get(B + "/sales/")
    assert res.status_code == 302 and "/login" in res.headers["Location"]


def test_the_desktop_app_lists_and_switches_branches(client, make_user):
    from tests.test_api import api_sign_in, get
    from tests.test_api_pages import post

    with_branch(make_user)
    token = api_sign_in(client)
    me = get(client, "/me", token).get_json()
    assert me["branch"]["key"] == "main" and [b["key"] for b in me["branches"]] == ["main", "nyamata"]
    res = post(client, "/branches/nyamata", token, {})
    assert res.status_code == 200 and res.get_json()["me"]["branch"]["key"] == "nyamata"
    new_token = res.get_json()["token"]
    assert get(client, "/sales", new_token).status_code == 200
    assert post(client, "/branches/nowhere", token, {}).status_code == 404


def test_numbers_count_up_across_branches(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    rice = add_product(admin)
    sign_in()
    go(client, "main")
    client.post(B + "/sales/new", data=sale_data([(rice.id, 1, 46000)]))
    go(client, "nyamata")
    row = User.query.filter_by(business_id=nyamata.id, username="jody.d").one()
    beans = add_product(row, name="Beans 25kg", qty=20)
    client.post(B + "/sales/new", data=sale_data([(beans.id, 1, 30000)]))
    numbers = sorted(s.invoice_no for s in Sale.query.all())
    assert numbers == ["S-INV-01", "S-INV-02"]                                # never S-INV-01 twice in one business
    from app.utils.txno import new_no
    first, second = new_no(company().id, "expense"), new_no(nyamata.id, "expense")
    assert first != second


def test_a_branch_has_the_main_branchs_details_until_it_gets_its_own(client, make_user, sign_in):
    admin, nyamata = with_branch(make_user)
    biz = company()
    biz.contact_phone, biz.tax_id = "+250 788 228 592", "108765432"
    nyamata.contact_phone = None
    db.session.commit()
    assert nyamata.info("contact_phone") == "+250 788 228 592" and nyamata.info("tax_id") == "108765432"
    assert nyamata.info("contact_address") == "Bugesera, Nyamata"           # its own
    nyamata.contact_phone = "+250 788 000 333"
    db.session.commit()
    assert nyamata.info("contact_phone") == "+250 788 000 333"


def test_one_device_at_a_time(app, make_user, sign_in, client):
    from tests.conftest import PASSWORD
    app.config["ONE_DEVICE"] = True
    make_user()
    sign_in()
    assert client.get(B + "/dashboard/").status_code == 200
    phone = app.test_client()
    phone.post("/firm/login", data={"business": "kigaliretail"})
    phone.post(B + "/login/", data={"username": "jody.d", "password": PASSWORD})
    from flask import g
    from tests.conftest import take_code, code_address
    phone.post(code_address("/firm"), data={"code": take_code()})
    g.pop("_login_user", None)                    # (the tests share one `g`: each "device" loads its own person)
    assert phone.get(B + "/dashboard/").status_code == 200
    g.pop("_login_user", None)
    res = client.get(B + "/dashboard/")                                      # the first device is signed out
    assert res.status_code == 302 and "/login" in res.headers["Location"]
    g.pop("_login_user", None)
    assert phone.get(B + "/dashboard/").status_code == 200


def test_offline_is_one_person_for_the_whole_business(app, make_user):
    from app.utils import offline_lock

    admin, nyamata = with_branch(make_user)
    from app.utils.branch_access import row_in
    row_in(admin, nyamata)
    db.session.commit()
    assert offline_lock._company_id(nyamata.id) == company().id
    assert offline_lock.active_session(nyamata.id) is None
