"""CountWell Personal properties: house, land, vehicle … with their proof-of-purchase PDFs."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("properties", __name__, url_prefix=PERSONAL_WORKSPACE + "/properties")

from app.routes.personal.properties import routes  # noqa: E402,F401
