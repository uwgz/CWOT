"""The blog (/blog): stories written on the platform, read by anyone."""
from app.models import BlogPost, Business
from app.routes.site import story_html
from tests.test_platform import platform_sign_in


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
    client.post(f"/altar/blog/{post.slug}/edit", data={"title": post.title, "slug": post.slug, "body": post.body,
                                                       "category": "Customer stories", "publish": "1"})
    assert BlogPost.query.one().is_published
    listing = client.get("/blog").get_data(as_text=True)
    assert post.title in listing
    page = client.get(f"/blog/{post.slug}").get_data(as_text=True)
    assert "<h2>What changed</h2>" in page and "<blockquote>Now I know.</blockquote>" in page and "<li>Stock</li>" in page
    client.post(f"/altar/blog/{post.slug}/edit", data={"action": "delete"})
    assert BlogPost.query.count() == 0


def test_story_text_is_escaped():
    html = str(story_html("<script>alert(1)</script> **bold**"))
    assert "<script>" not in html and "&lt;script&gt;" in html and "<b>bold</b>" in html


def test_blog_and_product_are_not_business_usernames():
    assert Business.username_problem("blog") and Business.username_problem("product")
