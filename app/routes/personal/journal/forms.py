from flask_wtf import FlaskForm
from wtforms import StringField, TextAreaField
from wtforms.validators import AnyOf, InputRequired

from app.models.personal.journal import MOODS
from app.utils.forms import strip

REQUIRED = "Title, entry text, and mood are required."


class EntryForm(FlaskForm):
    """New entry / Edit entry. body is the editor's HTML; it is cleaned before it is saved."""

    title = StringField("Title", filters=[lambda v: strip(v)[:200] if isinstance(v, str) else v],
                        validators=[InputRequired(REQUIRED)])
    body = TextAreaField("Entry", validators=[InputRequired(REQUIRED)])
    mood = StringField("Mood", validators=[AnyOf(MOODS, message=REQUIRED)])
