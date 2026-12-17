"""Platform → Subscribers: everyone who subscribed on /blog (welcome email, new stories, our news), and the news the
administrator sends them, in English and French (app/utils/newsletter.py)."""
from flask import abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import BlogPost, NewsSubscriber
from app.routes.platform import bp
from app.routes.platform.routes import _shared, platform_required


@bp.route("/subscribers")
@platform_required
def subscribers():
    people = NewsSubscriber.query.order_by(NewsSubscriber.unsubscribed_at.isnot(None), NewsSubscriber.id.desc()).all()
    active = sum(1 for s in people if s.active)
    stories = BlogPost.published().limit(20).all()
    return render_template("platform/subscribers.html", page="subscribers", people=people, active=active,
                           stories=stories, **_shared())


def _clean(name, limit):
    return (request.form.get(name) or "").replace("\r\n", "\n").strip()[:limit]


@bp.route("/subscribers/send", methods=["POST"])
@platform_required
def subscribers_send():
    """News to every subscriber, each in their language: a subject and a text in English and in French, and maybe a
    link (one of the stories, or any address)."""
    from app.utils.newsletter import send_news

    words = {"en": (" ".join(_clean("subject", 160).split()), _clean("text", 5000)),
             "fr": (" ".join(_clean("subject_fr", 160).split()), _clean("text_fr", 5000))}
    if not all(subject and text for subject, text in words.values()):
        flash("Write the subject and the text in English and in French.", "error")
        return redirect(url_for("platform.subscribers"))
    link = (request.form.get("link") or "").strip()[:500] or None
    if link and not (link.startswith("https://") or link.startswith("http://") or link.startswith("/")):
        flash("The link must be an address, like https://… or /blog/…", "error")
        return redirect(url_for("platform.subscribers"))
    n = send_news(words, link)
    flash(f"Sent to {n} subscriber{'s' if n != 1 else ''}." if n else "Nobody is subscribed yet: nothing was sent.",
          "success" if n else "info")
    return redirect(url_for("platform.subscribers"))


@bp.route("/subscribers/<int:sub_id>/remove", methods=["POST"])
@platform_required
def subscribers_remove(sub_id):
    """Remove someone from the list (they asked by email, for example). They can subscribe again on /blog."""
    sub = db.session.get(NewsSubscriber, sub_id) or abort(404)
    db.session.delete(sub)
    db.session.commit()
    flash(f"{sub.email} removed from the subscribers.", "success")
    return redirect(url_for("platform.subscribers"))
