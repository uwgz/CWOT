from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("partners", __name__, url_prefix=WORKSPACE_PREFIX + "/partners")

from app.routes.business.partners import routes  # noqa: E402,F401
