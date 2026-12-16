"""CountWell Personal: AI suggests — what to do to reach the goal, or to be on solid ground (app/insights)."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("insights", __name__, url_prefix=PERSONAL_WORKSPACE + "/ai")

from app.routes.personal.insights import routes  # noqa: E402,F401
