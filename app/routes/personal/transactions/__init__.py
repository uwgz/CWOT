"""CountWell Personal transactions: income, expenses, transfers, repeating ones and red / blue flags."""
from flask import Blueprint

from config import PERSONAL_WORKSPACE

bp = Blueprint("transactions", __name__, url_prefix=PERSONAL_WORKSPACE + "/transactions")

from app.routes.personal.transactions import routes  # noqa: E402,F401
