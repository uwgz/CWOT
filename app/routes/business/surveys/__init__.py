from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("surveys", __name__, url_prefix=WORKSPACE_PREFIX + "/surveys")
# The link people answer (no sign-in): /s/<token>, the same for every business — the token says which survey
public_bp = Blueprint("survey_public", __name__, url_prefix="/s")

from app.routes.business.surveys import public, routes  # noqa: E402,F401
