from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("stock", __name__, url_prefix=WORKSPACE_PREFIX + "/stock")

from app.routes.business.stock import photos, routes  # noqa: E402,F401
