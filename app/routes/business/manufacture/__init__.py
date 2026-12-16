from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("manufacture", __name__, url_prefix=WORKSPACE_PREFIX + "/manufacture")

from app.routes.business.manufacture import routes  # noqa: E402,F401
