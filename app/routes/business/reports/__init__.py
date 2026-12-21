from flask import Blueprint

from config import WORKSPACE_PREFIX

bp = Blueprint("reports", __name__, url_prefix=WORKSPACE_PREFIX + "/reports")

from app.routes.business.reports import goal, punch, routes, timesheet, trackers, weekly  # noqa: E402,F401
