"""The blog (/blog): stories written on the platform, read by anyone."""
from app.models import BlogPost, Business
from app.routes.site import story_html
from tests.test_platform import platform_sign_in


def photo():
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (1600, 900), "teal").save(out, "JPEG")
    out.seek(0)
    return out


def story(client, title="How a hardware shop follows its sales from Kigali", **extra):
    data = {"title": title, "summary": "Jean checks the shop every evening.", "category": "Customer stories",
            "body": "First paragraph.", "title_fr": "Une histoire", "summary_fr": "Jean vérifie la boutique chaque soir.",
            "body_fr": "Premier paragraphe.", "publish": "1", "cover": (photo(), "shop.jpg")}
    data.update(extra)
    return client.post("/altar/blog/new", data=data, content_type="multipart/form-data")


def test_the_platform_writes_a_story_and_everyone_reads_it(client):
    assert "coming soon" in client.get("/blog").get_data(as_text=True)          # none yet
    platform_sign_in(client)
    res = client.post("/altar/blog/new", data={"title": "How a hardware shop follows its sales from Kigali",
                                               "summary": "Jean checks the shop every evening.", "category": "Customer stories",
                                               "body": "First paragraph.\n\n## What changed\n\n> Now I know.\n\n- Sales\n- Stock",
                                               "author_name": "CountWell One", "business_name": "One Transport LTD"})
    assert res.status_code == 302
    post = BlogPost.query.one()
    assert post.slug == "how-a-hardware-shop-follows-its-sales-from-kigali" and not post.is_published    # a draft
    assert client.get(f"/blog/{post.slug}").status_code == 404
    res = client.post(f"/altar/blog/{post.slug}/edit", data={"title": post.title, "slug": post.slug, "body": post.body,
                                                             "category": "Customer stories", "publish": "1"})
    assert res.status_code == 422 and "French" in res.get_data(as_text=True) and "cover photo" in res.get_data(as_text=True)
    assert not BlogPost.query.one().is_published                         # in both languages, with its photo
    res = client.post(f"/altar/blog/{post.slug}/edit", content_type="multipart/form-data", data={
        "title": post.title, "slug": post.slug, "body": post.body, "category": "Customer stories", "publish": "1",
        "summary": "Jean checks the shop every evening.", "title_fr": "Comment une quincaillerie suit ses ventes depuis Kigali",
        "summary_fr": "Jean vérifie la boutique chaque soir.", "body_fr": "Premier paragraphe.", "cover": (photo(), "shop.jpg")})
    assert res.status_code == 302
    assert BlogPost.query.one().is_published
    listing = client.get("/blog").get_data(as_text=True)
    assert post.title in listing
    page = client.get(f"/blog/{post.slug}").get_data(as_text=True)
    assert "<h2>What changed</h2>" in page and "<blockquote>Now I know.</blockquote>" in page and "<li>Stock</li>" in page
    client.post("/language", data={"lang": "fr"})                       # in French: the French story
    page = client.get(f"/blog/{post.slug}").get_data(as_text=True)
    assert "Comment une quincaillerie suit ses ventes" in page and "Premier paragraphe." in page
    client.post("/language", data={"lang": "en"})
    client.post(f"/altar/blog/{post.slug}/edit", data={"action": "delete"})
    assert BlogPost.query.count() == 0


def test_story_text_is_escaped():
    html = str(story_html("<script>alert(1)</script> **bold**"))
    assert "<script>" not in html and "&lt;script&gt;" in html and "<b>bold</b>" in html


def test_blog_and_product_are_not_business_usernames():
    assert Business.username_problem("blog") and Business.username_problem("product")


def test_like_a_newspaper_the_newest_story_on_top(client):
    from datetime import date, timedelta

    from app.extensions import db

    platform_sign_in(client)
    for i, title in enumerate(["Older story", "Middle story", "Newest story"]):
        assert story(client, title=title).status_code == 302
        p = BlogPost.query.filter_by(title=title).one()
        p.published_on = date.today() - timedelta(days=10 - i)
    db.session.commit()
    page = client.get("/blog").get_data(as_text=True)
    lead, rest = page.split('class="site-latest"', 1)
    assert "Newest story" in lead and "Featured" in lead and "Older story" not in lead     # big, at the top
    assert "Middle story" in rest and "Older story" in rest and "Latest stories" in rest
    assert rest.index("Middle story") < rest.index("Older story")
    assert 'action="/blog/subscribe"' in page


def test_subscribe_welcome_new_stories_news_and_one_click_unsubscribe(app, client):
    import re

    from app.models import NewsSubscriber

    outbox = app.extensions.setdefault("mail_outbox", [])
    res = client.post("/blog/subscribe", data={"email": "not-an-email"})
    assert "subscribed=bad" in res.headers["Location"] and NewsSubscriber.query.count() == 0
    res = client.post("/blog/subscribe", data={"email": " Jean.Habimana@Example.com "})
    assert "subscribed=yes" in res.headers["Location"]
    sub = NewsSubscriber.query.one()
    assert sub.email == "jean.habimana@example.com" and sub.active
    welcome = outbox[-1]
    assert welcome["to"] == sub.email and "Welcome" in welcome["subject"] and f"/unsubscribe/{sub.token}" in welcome["text"]
    assert "Unsubscribe" in welcome["text"]
    assert "welcome email" in client.get(res.headers["Location"]).get_data(as_text=True)
    n = len(outbox)
    assert "already" in client.post("/blog/subscribe", data={"email": "jean.habimana@example.com"}).headers["Location"]
    assert len(outbox) == n                                                 # no second welcome
    client.post("/language", data={"lang": "fr"})
    client.post("/blog/subscribe", data={"email": "diane@example.com"})
    assert "Bienvenue" in outbox[-1]["subject"]                               # in their language
    client.post("/language", data={"lang": "en"})

    platform_sign_in(client)
    story(client, title="A new story")                                    # published: emailed once, to both
    sent = [m for m in outbox if m["subject"] in ("A new story", "Une histoire")]
    assert sorted(m["to"] for m in sent) == ["diane@example.com", "jean.habimana@example.com"]
    assert "/blog/a-new-story" in sent[0]["text"] and "/unsubscribe/" in sent[0]["text"]
    p = BlogPost.query.filter_by(title="A new story").one()
    client.post(f"/altar/blog/{p.slug}/edit", data={"title": p.title, "slug": p.slug, "body": p.body, "summary": p.summary,
                                                    "category": p.category, "publish": "1", "title_fr": p.title_fr,
                                                    "summary_fr": p.summary_fr, "body_fr": p.body_fr})
    assert len([m for m in outbox if m["subject"] in ("A new story", "Une histoire")]) == 2   # saved again: not again

    page = client.get("/altar/subscribers").get_data(as_text=True)              # the list, on the platform
    assert "jean.habimana@example.com" in page and "diane@example.com" in page and "French" in page
    assert client.post("/altar/subscribers/send", data={"subject": "Our news", "text": "Hello."}).status_code == 302
    assert not [m for m in outbox if m["subject"] == "Our news"]                    # French is needed too
    client.post("/altar/subscribers/send", data={"subject": "Our news", "text": "Receipts are here.\n\nTry them.",
                                                 "subject_fr": "Nos nouvelles", "text_fr": "Les reçus sont là.",
                                                 "link": "/blog/a-new-story"})
    assert [m["to"] for m in outbox if m["subject"] == "Our news"] == ["jean.habimana@example.com"]
    assert [m["to"] for m in outbox if m["subject"] == "Nos nouvelles"] == ["diane@example.com"]

    link = re.search(r"/unsubscribe/[\w-]+", welcome["text"]).group(0)
    assert "subscribed=no" in client.get(link).headers["Location"]           # one click
    assert not db_sub("jean.habimana@example.com").active
    story(client, title="After leaving")
    assert [m["to"] for m in outbox if m["subject"] == "After leaving"] == []  # only Diane: her French title
    diane = db_sub("diane@example.com")
    client.post(f"/altar/subscribers/{diane.id}/remove")
    assert db_sub("diane@example.com") is None


def db_sub(email):
    from app.models import NewsSubscriber

    return NewsSubscriber.query.filter_by(email=email).first()


def test_a_draft_can_be_previewed_by_the_platform_only(client):
    platform_sign_in(client)
    story(client, title="A draft story", publish="")                       # a draft, with its photo
    post = BlogPost.query.one()
    assert not post.is_published and client.get(f"/blog/{post.slug}").status_code == 404
    assert f"/altar/blog/{post.slug}/preview" in client.get("/altar/blog").get_data(as_text=True)
    page = client.get(f"/altar/blog/{post.slug}/preview").get_data(as_text=True)
    assert "A draft story" in page and "Draft: nobody else sees it" in page and "First paragraph." in page
    assert f"/altar/blog/{post.slug}/preview/cover.jpg" in page
    assert client.get(f"/altar/blog/{post.slug}/preview/cover.jpg").data[:2] == b"\xff\xd8"
    french = client.get(f"/altar/blog/{post.slug}/preview?in=fr").get_data(as_text=True)
    assert "Une histoire" in french and "Premier paragraphe." in french
    other = client.application.test_client()                              # not signed in: no preview
    assert other.get(f"/altar/blog/{post.slug}/preview").status_code == 302
