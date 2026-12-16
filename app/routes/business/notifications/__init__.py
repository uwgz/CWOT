from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("notifications", __name__, url_prefix=WORKSPACE_PREFIX + "/notifications")

from app.routes.business.notifications import routes  # noqa: E402,F401
