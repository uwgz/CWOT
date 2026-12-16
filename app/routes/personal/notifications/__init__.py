"""CountWell Personal notifications: the bell (what needs attention), also sent by email."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("notifications", __name__, url_prefix=PERSONAL_WORKSPACE + "/notifications")

from app.routes.personal.notifications import routes  # noqa: E402,F401
