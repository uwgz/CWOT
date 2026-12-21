"""Surveys: a link (/s/<token>) anyone can answer without signing in. Questions live on the survey with short ids,
so answers stay with them after edits. SurveyResponse.answers = {question id: answer}; a list answer is rows of
cells. The token is random and unique across businesses."""
import secrets

from app.extensions import db
from app.models.mixins import TenantMixin, TimestampMixin, utcnow

QUESTION_KINDS = {
    "text": "Short answer",
    "long": "Long answer",
    "number": "Number",
    "choice": "Pick one",
    "choices": "Pick one or more",
    "list": "List (add rows)",
}
COLUMN_KINDS = {"text": "Text", "number": "Number", "unit": "Unit (kg, l, dozen …)"}
# What a Unit box suggests on the phone (people can still type any other unit)
DEFAULT_UNITS = ["piece", "kg", "g", "l", "ml", "dozen", "bag", "sack", "box", "packet", "bottle", "bundle", "metre", "pair"]
# Ways people write the same unit -> one name, so "Rice per kgs" and "Rice per Kg" are counted together
UNIT_ALIASES = {
    "kgs": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg", "kilograms": "kg", "kilogramme": "kg",
    "gram": "g", "grams": "g", "gr": "g", "gramme": "g",
    "litre": "l", "litres": "l", "liter": "l", "liters": "l", "ltr": "l", "ltrs": "l", "lt": "l",
    "millilitre": "ml", "milliliter": "ml", "mls": "ml",
    "doz": "dozen", "dozens": "dozen", "dz": "dozen",
    "pc": "piece", "pcs": "piece", "pieces": "piece", "unit": "piece", "units": "piece", "item": "piece", "each": "piece",
    "bags": "bag", "sacks": "sack", "boxes": "box", "packets": "packet", "pkt": "packet", "pack": "packet",
    "bottles": "bottle", "bundles": "bundle", "meter": "metre", "meters": "metre", "metres": "metre", "m": "metre",
    "pairs": "pair",
}


def unit_key(text):
    """'Kgs' -> 'kg', ' Dozens ' -> 'dozen', 'bag 50kg' -> 'bag 50kg' (for grouping; shown as typed elsewhere)."""
    words = " ".join(str(text or "").lower().replace(".", " ").split())
    return UNIT_ALIASES.get(words, words)
TOKEN_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"    # no 0/o, 1/l/i: easy to read out or type from paper
TOKEN_LENGTH = 10


def new_token():
    return "".join(secrets.choice(TOKEN_LETTERS) for _ in range(TOKEN_LENGTH))


class Survey(TenantMixin, TimestampMixin, db.Model):
    __tablename__ = "surveys"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    intro = db.Column(db.String(600))                         # shown above the questions
    token = db.Column(db.String(16), nullable=False, unique=True, index=True)
    is_open = db.Column(db.Boolean, nullable=False, default=True)
    draft = db.Column(db.Boolean, nullable=False, default=False)    # made in steps; True until step 3 opens it
    questions = db.Column(db.JSON, nullable=False, default=list)
    created_by_name = db.Column(db.String(160))

    responses = db.relationship("SurveyResponse", back_populates="survey", cascade="all, delete-orphan",
                                passive_deletes=True, order_by="SurveyResponse.id")

    def question(self, qid):
        return next((q for q in self.questions or [] if q.get("id") == qid), None)

    @property
    def accepting(self):
        """Answers are taken: the survey is open and the business is on (not switched off)."""
        return bool(self.is_open and self.business and self.business.is_active)

    business = db.relationship("Business")


class SurveyResponse(TenantMixin, db.Model):
    __tablename__ = "survey_responses"

    id = db.Column(db.Integer, primary_key=True)
    survey_id = db.Column(db.Integer, db.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    answers = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    survey = db.relationship("Survey", back_populates="responses")
