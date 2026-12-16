from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("settings", __name__, url_prefix=WORKSPACE_PREFIX + "/settings")

from app.routes.business.settings import owners, routes  # noqa: E402,F401
