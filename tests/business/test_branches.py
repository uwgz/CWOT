"""Branches, stage 1: an administrator creates, changes and deletes branches; the platform sets how many are allowed.
(Signing in to a branch and every page per branch come next.)"""
from app.extensions import db
from app.models import Business, Product, Role
from app.utils import branches
from tests.business.test_sales import add_product
from tests.test_platform import platform_sign_in

B = "/kigaliretail"


def company():
    return Business.query.filter_by(username="kigaliretail").one()


def test_two_branches_free_main_included_and_a_new_one_starts_empty(client, make_user, sign_in):
    user = make_user()
    add_product(user)
    sign_in()
    assert branches.limit(company()) == 2 and branches.used(company()) == 1
    page = client.get(B + "/settings/").get_data(as_text=True)
    assert 'id="branches"' in page and "1 of 2" in page

    res = client.post(B + "/settings/branches", data={"name": "Nyamata", "address": "Bugesera, Nyamata", "phone": "+250 788 000 111"})
    assert res.status_code == 302
    nyamata = Business.query.filter_by(parent_id=company().id).one()
    assert (nyamata.branch_name, nyamata.branch_slug, nyamata.contact_address) == ("Nyamata", "nyamata", "Bugesera, Nyamata")
    assert nyamata.name == company().name and nyamata.currency == company().currency
    assert Product.query.filter_by(business_id=nyamata.id).count() == 0          # empty: nothing copied
    assert Product.query.filter_by(business_id=company().id).count() == 1        # the main branch keeps its data

    # the free ones are used: a third needs the platform
    res = client.post(B + "/settings/branches", data={"name": "Kigali"}, follow_redirects=True)
    assert b"contact CountWell One" in res.data and branches.used(company()) == 2


def test_a_branch_has_no_sign_in_address_of_its_own(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(B + "/settings/branches", data={"name": "Nyamata"})
    branch = Business.query.filter_by(parent_id=company().id).one()
    assert "~" in branch.username
    assert Business.find("nyamata") is None and Business.find(branch.username) is None
    assert client.get("/" + branch.username + "/sales/").status_code == 404


def test_short_names_are_checked_and_only_unique_inside_the_company(client, make_user, sign_in):
    make_user()
    make_user(business="One Transport LTD", username="jean.h")
    other = Business.query.filter_by(username="onetransportltd").one()
    branches.create(other, name="Nyamata")
    db.session.commit()
    sign_in()
    client.post(B + "/settings/branches", data={"name": "Nyamata"})               # same short name, other company: fine
    assert Business.query.filter_by(parent_id=company().id).count() == 1
    for bad in ({"name": "Sales"}, {"name": "x"}, {"name": "Main"}, {"name": "Juru", "slug": "ju ru"}):
        res = client.post(B + "/settings/branches", data=bad, follow_redirects=True)
        assert res.status_code == 200
    assert Business.query.filter_by(parent_id=company().id).count() == 1


def test_rename_and_delete_a_branch(client, make_user, sign_in):
    make_user()
    sign_in()
    client.post(B + "/settings/branches", data={"name": "Nyamata"})
    branch = Business.query.filter_by(parent_id=company().id).one()
    db.session.add(Product(business_id=branch.id, sku="RICE1000", name="Rice 50kg", quantity=5))   # something in it
    db.session.commit()
    client.post(B + "/settings/branches/nyamata/edit", data={"name": "Nyamata town", "slug": "nyamatatown", "address": "Main road"})
    db.session.refresh(branch)
    assert (branch.branch_name, branch.branch_slug, branch.contact_address) == ("Nyamata town", "nyamatatown", "Main road")
    client.post(B + "/settings/branches/main/edit", data={"name": "Juru", "slug": "juru"})       # the main branch too
    assert (company().branch_name, company().branch_slug, company().username) == ("Juru", "juru", "kigaliretail")

    res = client.post(B + "/settings/branches/nyamatatown/delete", data={"confirm": "nyamata"}, follow_redirects=True)
    assert b"Type nyamatatown" in res.data and Business.query.filter_by(parent_id=company().id).count() == 1
    client.post(B + "/settings/branches/nyamatatown/delete", data={"confirm": "nyamatatown"})
    assert Business.query.filter_by(parent_id=company().id).count() == 0
    assert Product.query.filter_by(business_id=branch.id).count() == 0
    assert client.post(B + "/settings/branches/juru/delete", data={"confirm": "juru"}).status_code == 302
    assert company() is not None                                         # the main branch can't be deleted


def test_only_administrators_manage_branches(client, make_user, sign_in):
    make_user()
    make_user(username="sam.k", role=Role.MANAGER)
    sign_in(username="sam.k")
    assert 'id="branches"' not in client.get(B + "/settings/").get_data(as_text=True)
    client.post(B + "/settings/branches", data={"name": "Nyamata"})
    assert Business.query.filter_by(parent_id=company().id).count() == 0


def test_the_platform_allows_more_branches_and_never_lists_them_as_businesses(client, make_user):
    make_user()
    biz = company()
    branches.create(biz, name="Nyamata")
    db.session.commit()
    platform_sign_in(client)
    page = client.get("/altar/").get_data(as_text=True)
    assert "2 of 2 used" in page and "~" + str(biz.id) + "~" not in page
    client.post("/altar/businesses/kigaliretail/branches", data={"limit": "1"})        # lower than they have: no
    assert company().branch_limit is None
    client.post("/altar/businesses/kigaliretail/branches", data={"limit": "5"})
    assert company().branch_limit == 5 and branches.can_add(company())
    branch = Business.query.filter_by(parent_id=biz.id).one()
    assert client.post(f"/altar/businesses/{branch.id}/delete", data={}).status_code == 404


def test_deleting_the_company_deletes_its_branches(client, make_user):
    from app.routes.platform.business.accounts import delete_business

    make_user()
    branch = branches.create(company(), name="Nyamata")
    db.session.commit()
    bid = branch.id
    delete_business(company())
    db.session.commit()
    assert db.session.get(Business, bid) is None and Business.query.count() == 0


def test_branches_are_created_and_changed_in_a_pop_up_from_any_page(client, make_user, sign_in):
    make_user()
    make_user(username="sam.k", role=Role.MANAGER)
    sign_in()
    page = client.get(B + "/dashboard/").get_data(as_text=True)
    assert 'id="branchModal"' in page and 'data-open-modal="branchModal"' in page
    res = client.post(B + "/settings/branches", data={"name": "Nyamata", "next": B + "/dashboard/"})
    assert res.headers["Location"].endswith(B + "/dashboard/")                  # back where the pop-up was opened
    assert client.post(B + "/settings/branches", data={"name": "Kigali", "next": "//evil.example"}).headers["Location"].endswith("#branches")
    settings = client.get(B + "/settings/").get_data(as_text=True)
    assert "/settings/branches/nyamata/edit" in settings and "/settings/branches/nyamata/delete" in settings
    client.post("/firm/logout")
    sign_in(username="sam.k")
    assert 'id="branchModal"' not in client.get(B + "/dashboard/").get_data(as_text=True)
