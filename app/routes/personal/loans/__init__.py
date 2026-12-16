"""CountWell Personal loans: money lent to or borrowed from someone, and its repayment."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("loans", __name__, url_prefix=PERSONAL_WORKSPACE + "/loans")

from app.routes.personal.loans import routes  # noqa: E402,F401
