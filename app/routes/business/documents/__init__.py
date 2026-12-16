from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("documents", __name__, url_prefix=WORKSPACE_PREFIX + "/documents")

from app.routes.business.documents import payments, routes  # noqa: E402,F401
