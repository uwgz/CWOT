from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("org", __name__, url_prefix=WORKSPACE_PREFIX + "/org-chart")

from app.routes.business.org import routes  # noqa: E402,F401
