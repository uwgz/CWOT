"""CountWell Business: AI suggests — what the business can change to make more profit (app/insights)."""
from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("insights", __name__, url_prefix=WORKSPACE_PREFIX + "/ai")

from app.routes.business.insights import routes  # noqa: E402,F401
