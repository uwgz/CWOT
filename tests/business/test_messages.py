"""Messages: to one person, or to everyone in the business. Unread numbers come with each page."""
import re

from app.extensions import db
from app.models import Message, Role, User
from app.routes.business.messages.services import peer_code, unread_count

B = "/kigaliretail/messages"


def to(user):
    """A conversation's address part: a generated code, never the database number."""
    return peer_code(user.business_id, user.id)


def everyone(user):
    return peer_code(user.business_id, 0)


def people(make_user):
    jody = make_user()
    marie = make_user(username="marie.u", role=Role.STAFF, name="Marie Uwera")
    eric = make_user(username="eric.n", role=Role.MANAGER, name="Eric Ndayisaba")
    return jody, marie, eric


def switch(client, sign_in, username):
    client.post("/firm/logout")
    sign_in(username=username)


def test_message_to_one_person(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in()
    assert client.post(f"{B}/{to(marie)}", data={"body": "Do we have cement?"}).status_code == 302
    msg = Message.query.one()
    assert msg.recipient_id == marie.id and msg.sender_name == "Jody D"
    assert unread_count(db.session.get(User, marie.id)) == 1
    assert unread_count(db.session.get(User, eric.id)) == 0          # not for Eric
    assert unread_count(db.session.get(User, jody.id)) == 0          # my own message is read

    switch(client, sign_in, "marie.u")
    page = client.get("/kigaliretail/sales/").get_data(as_text=True)
    assert 'data-msg-badge' in page and 'id="msgTab"' in page          # the number on the bar / the phone button
    page = client.get(f"{B}/{to(jody)}").get_data(as_text=True)
    assert "Do we have cement?" in page
    assert unread_count(db.session.get(User, marie.id)) == 0          # opened = read
    assert client.get(f"{B}/{to(eric)}").status_code == 200            # a conversation with nothing yet
    empty = client.get(f"{B}/{to(eric)}").get_data(as_text=True)
    # no message bubbles (data-msg="<id>"); the list beside it still shows the talk with Jody
    assert not re.search(r'data-msg="\d', empty) and 'id="chatEmpty"' in empty


def test_message_to_everyone(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in(username="marie.u")
    client.post(f"{B}/{everyone(jody)}", data={"body": "Shop opens at 9 tomorrow"})
    assert Message.query.one().recipient_id is None
    assert unread_count(db.session.get(User, jody.id)) == 1 and unread_count(db.session.get(User, eric.id)) == 1
    assert unread_count(db.session.get(User, marie.id)) == 0
    switch(client, sign_in, "eric.n")
    page = client.get(f"{B}/{everyone(jody)}").get_data(as_text=True)
    assert "Shop opens at 9 tomorrow" in page and "Marie Uwera" in page
    assert unread_count(db.session.get(User, eric.id)) == 0 and unread_count(db.session.get(User, jody.id)) == 1


def test_open_conversation_sends_and_receives_without_reloading(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in()
    res = client.post(f"{B}/{to(marie)}", data={"body": "Hello"}, headers={"X-Requested-With": "fetch"})
    out = res.get_json()
    assert out["ok"] and "Hello" in out["html"]
    first = out["last"]
    db.session.add(Message(business_id=jody.business_id, sender_id=marie.id, sender_name="Marie Uwera",
                           recipient_id=jody.id, body="Yes, 40 bags"))
    db.session.commit()
    out = client.get(f"{B}/{to(marie)}/new?after={first}").get_json()
    assert "Yes, 40 bags" in out["html"] and out["last"] > first and out["unread"] == 0
    assert client.get(f"{B}/count").get_json() == {"unread": 0}
    bad = client.post(f"{B}/{to(marie)}", data={"body": "   "}, headers={"X-Requested-With": "fetch"})
    assert bad.status_code == 422 and not bad.get_json()["ok"]


def test_no_messages_to_another_business(client, make_user, sign_in):
    people(make_user)
    stranger = make_user(business="Huye Movers", username="paul.k")
    sign_in()
    assert client.post(f"{B}/{to(stranger)}", data={"body": "Hi"}).status_code == 404
    assert client.get(f"{B}/{to(stranger)}").status_code == 404
    jody = User.query.filter_by(username="jody.d").first()
    marie = User.query.filter_by(username="marie.u").first()
    assert client.get(f"{B}/{marie.id}").status_code == 404           # database numbers don't open anything
    assert client.get(f"{B}/all").status_code == 404
    assert len(to(marie)) == 10 and to(marie) != to(jody) != everyone(jody)
    assert Message.query.count() == 0


def test_conversation_list(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in()
    client.post(f"{B}/{to(eric)}", data={"body": "Stock count at 4"})
    page = client.get(f"{B}/").get_data(as_text=True)
    assert page.index("Everyone") < page.index("Eric Ndayisaba") < page.index("Marie Uwera")   # talked-to first
    assert "Stock count at 4" in page


def test_chat_colours_and_photo_are_for_administrators(client, make_user, sign_in):
    from io import BytesIO

    from PIL import Image

    from app.models import Business

    jody, marie, eric = people(make_user)
    sign_in()
    out = client.post(f"{B}/color", data={"what": "mine", "value": "#7c3aed"}).get_json()
    assert out["ok"] and "--my-bubble:#7c3aed" in out["style"]
    client.post(f"{B}/color", data={"what": "theirs", "value": "mint"})
    client.post(f"{B}/color", data={"what": "bg", "value": "sand"})
    biz = Business.query.one()
    assert (biz.chat_mine, biz.chat_theirs, biz.chat_bg) == ("#7c3aed", "mint", "sand")
    page = client.get(f"{B}/{to(marie)}").get_data(as_text=True)
    assert "--my-bubble:#7c3aed" in page and "--their-day:#dcfce7" in page and 'id="bubbleColor"' in page
    client.post(f"{B}/color", data={"what": "mine", "value": "red; background:url(x)"})     # not a choice: default
    assert Business.query.one().chat_mine is None

    img = BytesIO(); Image.new("RGB", (40, 30), "#cc8844").save(img, "JPEG"); img.seek(0)
    out = client.post(f"{B}/background", data={"photo": (img, "wall.jpg")}, content_type="multipart/form-data").get_json()
    assert out["ok"] and "background.jpg" in out["url"]
    assert client.get(out["url"]).mimetype == "image/jpeg"
    assert client.post(f"{B}/background", data={"remove": "1"}).get_json()["url"] == ""

    switch(client, sign_in, "eric.n")                                              # a manager: sees, can't change
    assert client.post(f"{B}/color", data={"what": "mine", "value": "#16a34a"}).status_code == 403
    assert client.post(f"{B}/background", data={"remove": "1"}).status_code == 403
    assert 'id="bubbleColor"' not in client.get(f"{B}/{to(jody)}").get_data(as_text=True)


def test_seen_ticks_on_my_messages(client, make_user, sign_in):
    import re as _re

    jody, marie, eric = people(make_user)
    sign_in()
    client.post(f"{B}/{to(marie)}", data={"body": "Are you at the shop?"})
    page = client.get(f"{B}/{to(marie)}").get_data(as_text=True)
    assert _re.search(r'data-ticks data-seen=""', page)                        # sent, not seen yet
    switch(client, sign_in, "marie.u")
    client.get(f"{B}/{to(jody)}")                                             # Marie opens it
    switch(client, sign_in, "jody.d")
    page = client.get(f"{B}/{to(marie)}").get_data(as_text=True)
    assert 'data-ticks data-seen="1"' in page                                 # ✓✓ seen
    out = client.get(f"{B}/{to(marie)}/new?after=999999").get_json()
    assert out["reads"] and out["reads"][0][0] == "Marie"                     # the open page updates its ticks


def test_links_in_messages_can_be_clicked(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in()
    client.post(f"{B}/{to(marie)}", data={"body": "Look: https://example.com/stock/. And <b>this</b>"})
    page = client.get(f"{B}/{to(marie)}").get_data(as_text=True)
    assert '<a href="https://example.com/stock/" target="_blank"' in page   # the final "." stays outside the link
    assert "&lt;b&gt;this&lt;/b&gt;" in page                                  # anything else stays plain text


def test_deleting_messages(client, make_user, sign_in):
    from datetime import datetime, timedelta, timezone

    jody, marie, eric = people(make_user)                     # Jody: administrator; Marie: staff
    sign_in(username="marie.u")
    client.post(f"{B}/{to(jody)}", data={"body": "Wrong price, sorry"})
    client.post(f"{B}/{to(jody)}", data={"body": "Old message"})
    first, old = Message.query.order_by(Message.id).all()
    old.created_at = datetime.now(timezone.utc) - timedelta(minutes=31)
    db.session.commit()

    page = client.get(f"{B}/{to(jody)}").get_data(as_text=True)
    assert page.count("data-del ") == 1 and 'id="chatUndo"' in page            # a bin only on the recent one
    assert client.post(f"{B}/{to(jody)}/delete", data={"id": first.id}).get_json()["ok"]
    assert client.post(f"{B}/{to(jody)}/delete", data={"id": old.id}).status_code == 422     # over 30 minutes
    first = db.session.get(Message, first.id)
    assert first.deleted_at is not None and first.body == "" and not first.deleted_by_admin
    assert "This message was deleted" in client.get(f"{B}/{to(jody)}").get_data(as_text=True)
    assert unread_count(db.session.get(User, jody.id)) == 1                    # the deleted one isn't counted

    switch(client, sign_in, "eric.n")                                          # a manager: not someone else's
    client.post(f"{B}/{everyone(jody)}", data={"body": "Hello all"})
    mine = Message.query.filter_by(body="Hello all").one()
    switch(client, sign_in, "marie.u")
    assert client.post(f"{B}/{everyone(jody)}/delete", data={"id": mine.id}).status_code == 422

    switch(client, sign_in, "jody.d")                                          # the administrator: any message
    assert client.post(f"{B}/{to(marie)}/delete", data={"id": old.id}).get_json()["ok"]
    assert db.session.get(Message, old.id).deleted_by_admin
    out = client.get(f"{B}/{to(marie)}/new?after={old.id}&first={first.id}").get_json()
    assert set(out["deleted"]) == {first.id, old.id}                           # open pages swap them too


def test_reply_to_a_message(client, make_user, sign_in):
    jody, marie, eric = people(make_user)
    sign_in(username="marie.u")
    client.post(f"{B}/{to(jody)}", data={"body": "Do we have cement?"})
    question = Message.query.one()
    switch(client, sign_in, "jody.d")
    out = client.post(f"{B}/{to(marie)}", data={"body": "Yes, 40 bags", "reply_to": question.id},
                      headers={"X-Requested-With": "fetch"}).get_json()
    answer = Message.query.filter_by(body="Yes, 40 bags").one()
    assert answer.reply_to_id == question.id
    assert f'data-jump="{question.id}"' in out["html"] and "Do we have cement?" in out["html"]   # quoted above it
    client.post(f"{B}/{everyone(jody)}", data={"body": "Hi all", "reply_to": question.id})   # another conversation's
    assert Message.query.filter_by(body="Hi all").one().reply_to_id is None


def test_chat_about_a_line_sends_a_card_that_opens_it(client, make_user, sign_in):
    """⋮ › Chat: one message to each chosen person, ending with what it is about and a link back to that line."""
    jody, marie, eric = people(make_user)
    sign_in()
    listed = client.get(f"{B}/people").get_json()["people"]
    assert listed[0]["everyone"] and {p["name"] for p in listed[1:]} == {"Marie Uwera", "Eric Ndayisaba"}
    res = client.post(f"{B}/share", json={"to": [to(marie), to(eric)], "body": "Is this one paid?",
                                          "about": "Order S-INV-12 — One Transport LTD",
                                          "link": "/kigaliretail/sales/?q=S-INV-12#find=S-INV-12"})
    assert res.status_code == 200 and res.get_json()["sent"] == 2
    msg = Message.query.filter_by(recipient_id=marie.id).one()
    assert msg.body.startswith("Is this one paid?") and "↪ Order S-INV-12 — One Transport LTD" in msg.body
    assert "http://localhost/kigaliretail/sales/?q=S-INV-12#find=S-INV-12" in msg.body

    switch(client, sign_in, "marie.u")
    page = client.get(f"{B}/{to(jody)}").get_data(as_text=True)
    assert 'class="cw-ref-link"' in page and 'href="http://localhost/kigaliretail/sales/?q=S-INV-12#find=S-INV-12"' in page

    # nobody chosen, no words, or a link to another site: refused / dropped
    assert client.post(f"{B}/share", json={"to": [], "body": "Hi"}).status_code == 422
    assert client.post(f"{B}/share", json={"to": [to(jody)], "body": " "}).status_code == 422
    client.post(f"{B}/share", json={"to": [to(jody)], "body": "Look", "about": "x", "link": "https://evil.example/"})
    assert "evil" not in Message.query.order_by(Message.id.desc()).first().body
