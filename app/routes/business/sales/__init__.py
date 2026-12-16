from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("sales", __name__, url_prefix=WORKSPACE_PREFIX + "/sales")

from app.routes.business.sales import routes  # noqa: E402,F401
