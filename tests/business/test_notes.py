from app.models import Role


def test_notes_explain_every_section(client, make_user, sign_in):
    make_user(username="vera.v", role=Role.VIEW_ONLY, name="Vera V")
    sign_in(username="vera.v")
    page = client.get("/kigaliretail/notes/").data
    for anchor in (b'id="loss-capacity"', b'id="net-burn-rate"', b'id="cogs"', b'id="org-chart"', b'id="minimum-level"',
                   b'id="pricing"', b'id="price-method"', b'id="price-expenses"'):
        assert anchor in page
    assert b"Your numbers today" not in page          # only administrators see the business's money
