from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("workreports", __name__, url_prefix=WORKSPACE_PREFIX + "/work-reports")

from app.routes.business.workreports import routes  # noqa: E402,F401
