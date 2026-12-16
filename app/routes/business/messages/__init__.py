from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("messages", __name__, url_prefix=WORKSPACE_PREFIX + "/messages")

from app.routes.business.messages import routes  # noqa: E402,F401
