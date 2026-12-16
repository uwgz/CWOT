"""CountWell Personal dashboard: net worth, income vs expenses, where the money goes."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("dashboard", __name__, url_prefix=PERSONAL_WORKSPACE + "/dashboard")

from app.routes.personal.dashboard import routes  # noqa: E402,F401
