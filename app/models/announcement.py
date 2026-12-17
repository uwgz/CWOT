"""Announcements from CountWell One (Platform → Announcements), shown during sign-in to people with an account."""
from datetime import date

from app.extensions import db
from app.models.mixins import TimestampMixin

KINDS = {"news": ("New", "#10b981"), "coming": ("Coming soon", "#f59e0b"), "wish": ("Wishes", "#ec4899"),
         "notice": ("Notice", "#3b82f6")}


class Announcement(TimestampMixin, db.Model):
    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(12), nullable=False, default="news")
    title = db.Column(db.String(100), nullable=False)
    body = db.Column(db.String(600), nullable=False, default="")
    title_fr = db.Column(db.String(100))                 # in French (shown to people using French); required when saved
    body_fr = db.Column(db.String(600))
    starts_on = db.Column(db.Date, nullable=False, default=date.today)    # the day it was written (shown under it)
    ends_on = db.Column(db.Date)                         # (not used: it shows until the platform stops it)
    stopped_at = db.Column(db.DateTime(timezone=True))   # Stop on the platform; empty = showing

    @property
    def kind_label(self):
        return KINDS.get(self.kind, KINDS["news"])[0]

    @property
    def color(self):
        return KINDS.get(self.kind, KINDS["news"])[1]

    def text(self, lang):
        """(title, body) in the person's language when written in it."""
        if lang == "fr" and self.title_fr:
            return self.title_fr, self.body_fr or self.body
        return self.title, self.body

    def showing(self, today=None):
        return self.stopped_at is None

    @classmethod
    def current(cls, today=None):
        """What shows now (everything the platform hasn't stopped), newest first."""
        return cls.query.filter(cls.stopped_at.is_(None)).order_by(cls.starts_on.desc(), cls.id.desc()).all()
