from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("seen", __name__, url_prefix=WORKSPACE_PREFIX + "/seen")

from app.routes.business.seen import routes  # noqa: E402,F401
