from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("proofs", __name__, url_prefix=WORKSPACE_PREFIX + "/proofs")

from app.routes.business.proofs import routes  # noqa: E402,F401
