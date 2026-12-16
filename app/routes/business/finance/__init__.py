from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("finance", __name__, url_prefix=WORKSPACE_PREFIX + "/finance")

from app.routes.business.finance import owners, routes  # noqa: E402,F401
