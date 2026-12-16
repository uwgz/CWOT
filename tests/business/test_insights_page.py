"""AI suggests page (CountWell Business): in the menu only while the business has the feature, an administrator
agrees to the terms once, managers see their branch's suggestions, staff never."""
from app.extensions import db
from app.models import Business, Role
from app.utils import features


def turn_on(business):
    features.record("Test", business, "ai", months=1, free=True)
    db.session.commit()


def test_off_it_is_not_in_the_menu_and_the_page_says_so(client, make_user, sign_in):
    user = make_user()
    sign_in()
    home = client.get(f"/{user.business.username}/dashboard/").get_data(as_text=True)
    assert "Dashboard" in home                                   # the page itself, not a redirect
    assert "AI suggests" not in home
    page = client.get(f"/{user.business.username}/ai").get_data(as_text=True)
    assert "AI suggests is off" in page


def test_an_administrator_agrees_then_the_suggestions_show(client, make_user, sign_in):
    user = make_user()
    turn_on(user.business)
    sign_in()
    base = f"/{user.business.username}"
    assert "AI suggests" in client.get(f"{base}/dashboard/").get_data(as_text=True)
    assert "Show the suggestions" in client.get(f"{base}/ai").get_data(as_text=True)
    client.post(f"{base}/ai/agree", data={"agree": "1"})
    assert db.session.get(Business, user.business_id).ai_terms_at is not None
    page = client.get(f"{base}/ai").get_data(as_text=True)
    assert "The wording is CountWell One" in page            # AI_SUGGESTS_SEND is empty in tests


def test_a_manager_cannot_agree(client, make_user, sign_in):
    admin = make_user()
    turn_on(admin.business)
    make_user(username="mo.m", role=Role.MANAGER, name="Mo M")
    sign_in(username="mo.m")
    base = f"/{admin.business.username}"
    assert "An administrator of the business needs to agree" in client.get(f"{base}/ai").get_data(as_text=True)
    assert client.post(f"{base}/ai/agree", data={"agree": "1"}).status_code == 403


def test_staff_cannot_open_it(client, make_user, sign_in):
    admin = make_user()
    turn_on(admin.business)
    make_user(username="sam.s", role=Role.STAFF, name="Sam S")
    sign_in(username="sam.s")
    assert client.get(f"/{admin.business.username}/ai").status_code == 403


def test_view_full_analysis_shows_every_number_and_the_finance_check(client, make_user, sign_in):
    user = make_user()
    turn_on(user.business)
    sign_in()
    base = f"/{user.business.username}"
    client.post(f"{base}/ai/agree", data={"agree": "1"})
    assert "View full analysis" in client.get(f"{base}/ai").get_data(as_text=True)
    assert "How we worked this out" not in client.get(f"{base}/ai").get_data(as_text=True)
    import re
    first = re.search(r"/ai/([a-z2-9]{10})\"", client.get(f"{base}/ai").get_data(as_text=True)).group(1)
    again = re.search(r"/ai/([a-z2-9]{10})\"", client.get(f"{base}/ai").get_data(as_text=True)).group(1)
    assert first != again                                                       # random, a new one each time
    page = client.get(f"{base}/ai/{first}").get_data(as_text=True)
    assert "Worked out now" in page
    for part in ("Dates", "Records read", "Check against the Finance page", "Products sold", "Stock", "Team",
                 "Month by month"):
        assert part in page
    assert "✗ Different" not in page



def test_only_a_well_formed_code_opens_it(client, make_user, sign_in):
    user = make_user()
    turn_on(user.business)
    sign_in()
    client.post(f"/{user.business.username}/ai/agree", data={"agree": "1"})
    assert client.get(f"/{user.business.username}/ai/12345").status_code == 404           # not a code
    assert client.get(f"/{user.business.username}/ai/abcdefghjk").status_code == 200      # any code: nothing is saved
