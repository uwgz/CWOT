from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("dashboard", __name__, url_prefix=WORKSPACE_PREFIX + "/dashboard")

from app.routes.business.dashboard import routes  # noqa: E402,F401
