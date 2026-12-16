"""CountWell Personal journal: private notes with a mood, on a calendar."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("journal", __name__, url_prefix=PERSONAL_WORKSPACE + "/journal")

from app.routes.personal.journal import routes  # noqa: E402,F401
