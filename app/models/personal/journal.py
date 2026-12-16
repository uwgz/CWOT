"""CountWell Personal: the journal (private notes with a mood)."""
from app.extensions import db
from app.models.mixins import utc_naive

MOODS = ["😄 Great", "🙂 Good", "😐 Okay", "😕 Low", "😞 Rough"]


class PersonalJournalEntry(db.Model):
    __tablename__ = "personal_journal_entries"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("personal_users.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    mood = db.Column(db.String(32), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_naive, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=utc_naive, onupdate=utc_naive, nullable=False
    )

    user = db.relationship("PersonalUser", back_populates="journal_entries")
