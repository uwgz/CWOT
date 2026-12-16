from flask import Blueprint

from config import PLATFORM_PREFIX

bp = Blueprint("platform", __name__, url_prefix=PLATFORM_PREFIX)

from app.routes.platform import announcements, blog, downloads, recover, routes, settings  # noqa: E402,F401
