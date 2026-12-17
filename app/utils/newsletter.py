"""Subscribers (/blog → Subscribe): a welcome email at once; then each new story on its day (once), and the news the
platform administrator sends (Platform → Subscribers). Each in the subscriber's language, each with a one-click
unsubscribe link."""
import secrets
from datetime import date

from flask import current_app, url_for

from app.extensions import db
from app.models import BlogPost, NewsSubscriber
from app.models.mixins import utcnow
from app.utils.i18n import translate


def _active():
    return NewsSubscriber.query.filter(NewsSubscriber.unsubscribed_at.is_(None)).order_by(NewsSubscriber.id)


def _send(sub, subject, *, title, intro=None, paragraphs=(), button=None, badge=None):
    """One email to one subscriber, ending with how to stop them (one click)."""
    from app.utils.mail import send_email

    bye = url_for("site.news_unsubscribe", token=sub.token, _external=True)
    return send_email(sub.email, subject, tone="info", badge=badge, title=title, intro=intro, paragraphs=list(paragraphs),
                      button=button, footer_quote=False,
                      note=translate("You get this because you subscribed on the CountWell One blog. Don't want these "
                                     "emails? Unsubscribe with one click: {link}", lang=sub.lang, link=bye))


def subscribe(email, lang):
    """Subscribed now (again, if they had left), with a welcome email. Already subscribed: nothing is sent again.
    Returns (subscriber, new)."""
    sub = NewsSubscriber.query.filter_by(email=email).first()
    if sub is not None and sub.active:
        return sub, False
    if sub is None:
        sub = NewsSubscriber(email=email, token=secrets.token_urlsafe(24))
        db.session.add(sub)
    sub.lang, sub.unsubscribed_at = lang, None
    db.session.commit()
    _send(sub, translate("Welcome to the CountWell One blog", lang=sub.lang),
          title=translate("Welcome!", lang=sub.lang),
          intro=translate("Thank you for subscribing. You will get each new story from businesses that use CountWell "
                          "One, and our news, by email.", lang=sub.lang),
          button=(translate("Read the stories", lang=sub.lang), url_for("site.blog", _external=True)))
    return sub, True


def unsubscribe(token):
    sub = NewsSubscriber.query.filter_by(token=token or "").first()
    if sub is not None and sub.unsubscribed_at is None:
        sub.unsubscribed_at = utcnow()
        db.session.commit()
    return sub


def tell_subscribers(post):
    """A published story to every subscriber (once). Returns how many emails went."""
    if not post.is_published or post.notified_on is not None:
        return 0
    post.notified_on = date.today()
    db.session.commit()                                  # (marked first: two servers never send it twice)
    read = url_for("site.blog_post", slug=post.slug, _external=True)
    sent = 0
    for sub in _active():
        title, summary, _ = post.words(sub.lang)
        _send(sub, title, badge=translate("New story", lang=sub.lang), title=title, intro=summary or None,
              button=(translate("Read the story", lang=sub.lang), read))
        sent += 1
    return sent


def tell_due():
    """The daily job: stories whose day has come and that weren't emailed yet."""
    sent = 0
    for post in BlogPost.published().filter(BlogPost.notified_on.is_(None)).all():
        try:
            sent += tell_subscribers(post)
        except Exception:  # noqa: BLE001 — one story must not stop the daily jobs
            db.session.rollback()
            current_app.logger.exception("Story emails failed for %s", post.slug)
    return sent


def send_news(words, link=None):
    """The platform's news to every subscriber, in their language. words: {"en": (subject, text), "fr": (…)}; link:
    an address to open (a story, a page), or None. Returns how many emails went."""
    sent = 0
    for sub in _active():
        subject, text = words["fr"] if sub.lang == "fr" else words["en"]
        _send(sub, subject, title=subject, paragraphs=[p for p in text.split("\n\n") if p.strip()],
              button=(translate("Open", lang=sub.lang), link) if link else None)
        sent += 1
    return sent
