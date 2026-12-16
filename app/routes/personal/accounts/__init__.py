"""CountWell Personal accounts: bank, savings, credit and cash, each in its own currency."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("accounts", __name__, url_prefix=PERSONAL_WORKSPACE + "/accounts")

from app.routes.personal.accounts import owners, routes  # noqa: E402,F401
