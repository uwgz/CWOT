from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("employees", __name__, url_prefix=WORKSPACE_PREFIX + "/employees")

from app.routes.business.employees import routes  # noqa: E402,F401
