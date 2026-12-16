"""CountWell Personal sign-in: log in, forgot / reset password, log out (no sign-up: the platform creates accounts)."""
from flask import Blueprint

from config import PERSONAL_PREFIX

bp = Blueprint("auth", __name__, url_prefix=PERSONAL_PREFIX)   # personal.auth.…: /private/login, /private/forgot-password …

from app.routes.personal.auth import routes  # noqa: E402,F401
