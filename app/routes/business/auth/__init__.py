from flask import Blueprint

from config import BUSINESS_PREFIX

bp = Blueprint("auth", __name__, url_prefix=BUSINESS_PREFIX)

from app.routes.business.auth import routes  # noqa: E402,F401
