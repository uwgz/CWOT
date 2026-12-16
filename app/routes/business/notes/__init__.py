from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("notes", __name__, url_prefix=WORKSPACE_PREFIX + "/notes")

from app.routes.business.notes import routes  # noqa: E402,F401
