from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("todo", __name__, url_prefix=WORKSPACE_PREFIX + "/todo")

from app.routes.business.todo import routes  # noqa: E402,F401
