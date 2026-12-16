"""Platform → Blog: the stories on /blog (app/models/blog.py). Only real stories, told with the business's agreement."""
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import BlogPost
from app.models.blog import CATEGORIES
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required


@bp.route("/blog")
@platform_required
def blog_list():
    posts = BlogPost.query.order_by(BlogPost.published_on.desc().nullsfirst(), BlogPost.id.desc()).all()
    return render_template("platform/blog.html", page="blog", posts=posts, today=date.today(), **_shared())


def _form(post, error=None, status=200):
    return render_template("platform/blog_edit.html", page="blog", post=post, categories=CATEGORIES, error=error,
                           **_shared()), status


@bp.route("/blog/new", methods=["GET", "POST"])
@platform_required
def blog_new():
    if request.method == "POST":
        return _save(BlogPost())
    return _form(None)


@bp.route("/blog/<slug>/edit", methods=["GET", "POST"])
@platform_required
def blog_edit(slug):
    post = BlogPost.query.filter_by(slug=slug).first() or abort(404)
    if request.method == "POST":
        if request.form.get("action") == "delete":
            db.session.delete(post)
            db.session.commit()
            flash("Story deleted.", "success")
            return redirect(url_for("platform.blog_list"))
        return _save(post)
    return _form(post)


def _clean(name, limit):
    return " ".join((request.form.get(name) or "").split())[:limit]


def _save(post):
    from app.utils.images import ImageError, picture_jpeg

    title = _clean("title", 160)
    if not title:
        return _form(post if post.id else None, "Give the story a title.", 422)
    slug = BlogPost.make_slug(request.form.get("slug") or title)
    taken = BlogPost.query.filter(BlogPost.slug == slug, BlogPost.id != (post.id or 0)).first()
    if taken is not None:
        return _form(post if post.id else None, f"Another story already has the address /blog/{slug}. Change it.", 422)
    post.title, post.slug = title, slug
    post.category = request.form.get("category") if request.form.get("category") in CATEGORIES else CATEGORIES[0]
    post.summary = _clean("summary", 300)
    post.body = (request.form.get("body") or "").replace("\r\n", "\n").strip()[:60000]
    post.author_name = _clean("author_name", 80) or "CountWell One"
    post.author_role = _clean("author_role", 80) or None
    post.business_name = _clean("business_name", 120) or None
    if request.form.get("publish"):
        try:
            post.published_on = date.fromisoformat(request.form.get("published_on") or "")
        except ValueError:
            post.published_on = post.published_on or date.today()
    else:
        post.published_on = None
    picture = request.files.get("cover")
    if picture and picture.filename:
        try:
            post.cover = picture_jpeg(picture)
        except ImageError as exc:
            db.session.rollback()
            return _form(post if post.id else None, str(exc), 422)
        post.cover_version = (post.cover_version or 0) + 1
    if request.form.get("remove_cover"):
        post.cover, post.cover_version = None, None
    if post.id is None:
        db.session.add(post)
    db.session.commit()
    flash("Story published: it is on /blog." if post.is_published else
          ("Story saved. It shows on its day." if post.published_on else "Draft saved: nobody sees it yet."), "success")
    return redirect(url_for("platform.blog_edit", slug=post.slug))
