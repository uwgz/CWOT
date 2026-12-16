"""CountWell One on the phone's home screen (the web always needs the internet).

    /media/manifest/<business>.webmanifest   a business: its name and logo, opens /<business>/
    /media/manifest/personal.webmanifest     CountWell Personal (starts at /private/)
    /media/manifest/platform.webmanifest     the platform (/altar/)
    /media/icon/<business>-<192|512>.png      a business's logo on a white square
"""
from io import BytesIO

from flask import Blueprint, abort, jsonify, request, send_file, url_for

from config import PERSONAL_PREFIX, PLATFORM_PREFIX

bp = Blueprint("pwa", __name__)
THEME = "#0a2a31"
SIZES = (192, 512)


def _countwell_icons():
    return [{"src": url_for("static", filename=f"img/icon-{s}.png"), "sizes": f"{s}x{s}", "type": "image/png",
             "purpose": "any maskable"} for s in SIZES]


def _manifest(name, short_name, start, icons, description, scope=None):
    data = {"name": name, "short_name": short_name[:24], "description": description, "start_url": start,
            "scope": scope or start, "id": start, "display": "standalone", "background_color": "#ffffff",
            "theme_color": THEME, "icons": icons}
    response = jsonify(data)
    response.mimetype = "application/manifest+json"
    response.headers["Cache-Control"] = "no-cache"
    return response


@bp.route("/media/manifest/personal.webmanifest")
def personal_manifest():
    # starts at /private/; the scope is the whole site, as pages live under each username
    return _manifest("CountWell Personal", "CountWell One", PERSONAL_PREFIX + "/", _countwell_icons(),
                     "Your own money: accounts, spending, loans and goals.", scope="/")


@bp.route("/media/manifest/platform.webmanifest")
def platform_manifest():
    return _manifest("CountWell Platform", "Platform", PLATFORM_PREFIX + "/", _countwell_icons(),
                     "Running CountWell One: businesses and subscriptions.")


def _business(username):
    from app.models import Business

    business = Business.query.filter_by(username=(username or "").lower()).first()
    if business is None:
        abort(404)
    return business


@bp.route("/media/manifest/<username>.webmanifest")
def business_manifest(username):
    business = _business(username)
    if business.logo_version:
        icons = [{"src": url_for("pwa.business_icon", username=business.username, size=s, v=business.logo_version),
                  "sizes": f"{s}x{s}", "type": "image/png", "purpose": "any"} for s in SIZES]
    else:
        icons = _countwell_icons()
    return _manifest(business.name, business.name, f"/{business.username}/", icons,
                     f"{business.name} on CountWell One: orders, stock and money.")


@bp.route("/media/icon/<username>-<int:size>.png")
def business_icon(username, size):
    if size not in SIZES:
        abort(404)
    business = _business(username)
    data = business.logo if business.logo_version else None
    if not data:                                     # no logo, or one not in Vercel Blob
        abort(404)
    from PIL import Image

    logo = Image.open(BytesIO(data)).convert("RGBA")
    logo.thumbnail((int(size * 0.76), int(size * 0.76)), Image.LANCZOS)
    square = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    square.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    out = BytesIO()
    square.convert("RGB").save(out, "PNG", optimize=True)
    response = send_file(BytesIO(out.getvalue()), mimetype="image/png", max_age=0)
    response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if request.args.get("v")
                                         else "no-cache")
    return response


def home_screen():
    """{"area", "name"} of this page, for templates/_app_head.html."""
    from flask import session
    from flask_login import current_user

    if (request.blueprint or "").startswith("platform"):
        from app.utils.session_guard import PLATFORM_KEY

        return {"area": "platform", "name": "CountWell Platform"} if session.get(PLATFORM_KEY) else {"area": "public"}
    if not getattr(current_user, "is_authenticated", False):
        return {"area": "public"}
    if current_user.kind == "personal":
        return {"area": "personal", "name": "CountWell Personal"}
    return {"area": "business", "name": current_user.business.name}
