from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("branches", __name__, url_prefix=WORKSPACE_PREFIX + "/branch")

from app.routes.business.branches import routes  # noqa: E402,F401
