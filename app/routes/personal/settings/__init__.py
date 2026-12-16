"""CountWell Personal settings: profile, base currency, heir, flags, password, email."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("settings", __name__, url_prefix=PERSONAL_WORKSPACE + "/settings")

from app.routes.personal.settings import routes  # noqa: E402,F401
