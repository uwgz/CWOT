"""AI suggests: Gemini's words, kept so it isn't asked again for the same suggestions. Only words with
{placeholders}, never numbers. One row per owner and language."""
from app.extensions import db
from app.models.mixins import utc_naive


class InsightText(db.Model):
    __tablename__ = "insight_texts"

    id = db.Column(db.Integer, primary_key=True)
    owner = db.Column(db.String(30), nullable=False)        # "p:12" (a personal account) · "b:7" (a business or branch)
    lang = db.Column(db.String(5), nullable=False)
    signature = db.Column(db.String(32), nullable=False)    # which suggestions these words are for (wording.signature)
    words = db.Column(db.Text, nullable=False)              # JSON: {"summary": …, "items": {id: {"title", "text"}}}
    made_at = db.Column(db.DateTime, nullable=False, default=utc_naive)

    __table_args__ = (db.UniqueConstraint("owner", "lang", name="uq_insight_texts_owner_lang"),)

