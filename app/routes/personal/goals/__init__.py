"""CountWell Personal goal: one savings target at a time, with progress and history."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("goals", __name__, url_prefix=PERSONAL_WORKSPACE + "/goals")

from app.routes.personal.goals import routes  # noqa: E402,F401
