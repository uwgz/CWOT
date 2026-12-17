"""The blog (/blog): stories of businesses that use CountWell One, and advice, written on the platform
(Platform → Blog). Only real stories, told with the business's agreement."""
import re
from datetime import date

from app.extensions import db
from app.models.mixins import TimestampMixin
from app.utils.blobstore import StoredFile

CATEGORIES = ["Customer stories", "Running your business", "Product news"]


class BlogPost(TimestampMixin, db.Model):
    __tablename__ = "blog_posts"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(80), nullable=False, unique=True, index=True)      # /blog/<slug>
    title = db.Column(db.String(160), nullable=False)
    summary = db.Column(db.String(300), nullable=False, default="")
    body = db.Column(db.Text, nullable=False, default="")       # paragraphs; "## " a heading, "> " a quote, "- " a list
    category = db.Column(db.String(40), nullable=False, default=CATEGORIES[0])
    author_name = db.Column(db.String(80), nullable=False, default="CountWell One")
    author_role = db.Column(db.String(80))
    business_name = db.Column(db.String(120))                   # the business the story is about
    # in French (needed to publish): people reading the site in French see these
    title_fr = db.Column(db.String(160))
    summary_fr = db.Column(db.String(300))
    body_fr = db.Column(db.Text)
    notified_on = db.Column(db.Date)                            # the subscribers were emailed about it (once)
    cover = db.deferred(db.Column(StoredFile("blog", "image/jpeg")))
    cover_version = db.Column(db.Integer)
    published_on = db.Column(db.Date)                           # empty = a draft (nobody sees it)

    @property
    def is_published(self):
        return self.published_on is not None and self.published_on <= date.today()

    def words(self, lang=None):
        """(title, summary, body) in the page's language: French when it is French and the story has it."""
        from app.utils.i18n import current

        if (lang or current()) == "fr" and self.title_fr:
            return self.title_fr, self.summary_fr or self.summary, self.body_fr or self.body
        return self.title, self.summary, self.body

    @property
    def title_here(self):
        return self.words()[0]

    @property
    def summary_here(self):
        return self.words()[1]

    @property
    def minutes(self):
        """Reading time: about 200 words a minute."""
        return max(1, round(len(re.findall(r"\w+", f"{self.summary} {self.body}")) / 200))

    @staticmethod
    def make_slug(title):
        return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", (title or "").lower())).strip("-")[:80] or "story"

    @classmethod
    def published(cls):
        return (cls.query.filter(cls.published_on.isnot(None), cls.published_on <= date.today())
                .order_by(cls.published_on.desc(), cls.id.desc()))


class NewsSubscriber(TimestampMixin, db.Model):
    """Someone who subscribed on /blog: a welcome email at once, then each new story and the news the platform sends
    (Platform → Subscribers). Every email has a one-click unsubscribe link (the token)."""
    __tablename__ = "news_subscribers"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    lang = db.Column(db.String(5), nullable=False, default="en")       # the emails' language: the site's when subscribing
    token = db.Column(db.String(40), nullable=False, unique=True, index=True)
    unsubscribed_at = db.Column(db.DateTime(timezone=True))

    @property
    def active(self):
        return self.unsubscribed_at is None
