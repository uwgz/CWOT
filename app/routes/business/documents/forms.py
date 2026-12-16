from flask_wtf import FlaskForm
from wtforms import FileField, HiddenField, RadioField, StringField
from wtforms.validators import DataRequired, Length, Optional


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class DocumentForm(FlaskForm):
    """Upload a document (file required) or change one (document_id set, no file)."""

    document_id = HiddenField()
    title = StringField("Title", filters=[_strip],
                        validators=[DataRequired("Give the document a title, e.g. Employment contract — Marie"), Length(max=120)])
    file = FileField("File")
    visibility = RadioField("Who can see it", default="all", validate_choice=False)    # checked in services
    employee_id = StringField("For which person")       # the person picker (a <select>); not hidden, so hidden_tag skips it
    note = StringField("Note", filters=[_strip], validators=[Optional(), Length(max=300)])
