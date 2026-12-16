"""Quotes of the day (app/utils/quotes.py picks one a day): a business's own (business_id, added in Notes) or a
person's favourites (personal_user_id, CountWell Personal Journal)."""
from app.extensions import db
from app.models.mixins import utcnow

TEXT_MAX = 400
AUTHOR_MAX = 120


class Quote(db.Model):
    __tablename__ = "quotes"

    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(TEXT_MAX), nullable=False)
    author = db.Column(db.String(AUTHOR_MAX))
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    personal_user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id", ondelete="CASCADE"), index=True)
    created_by_name = db.Column(db.String(160))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def as_dict(self):
        return {"text": self.text, "author": self.author or "", "own": True, "id": self.id}
