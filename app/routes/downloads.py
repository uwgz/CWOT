"""The desktop app's downloads, for people given a code while the Desktop app is paid.

    GET  /firm/download            the page (others: sign-in, or Page not found)
    GET  /firm/download/setup      the installer, from GitHub
    GET  /desktop/updates/<file>   Velopack updates

Releases live in a private GitHub repository (desktop/build.ps1 -Release); the server fetches them with its own
token. Set DESKTOP_REPO (owner/repository) and GITHUB_TOKEN in Vercel."""
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.request

from flask import Blueprint, Response, abort, current_app, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException

from app.extensions import db
from app.models.mixins import utcnow
from config import BUSINESS_PREFIX

bp = Blueprint("downloads", __name__)

# 16 characters people can read out and type: no 0/O, 1/I/L
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
# Velopack names its installers <id>-<channel>-Setup.exe: the small one (channel win) and the offline one. The release
# also holds a copy of the small one named cwo.exe (desktop/build.ps1): that is what people download.
DOWNLOAD_NAME = "cwo.exe"
FILES = {                     # people download the installer only (the build still makes the offline one)
    "setup": lambda n: n.lower().endswith("setup.exe") and "offline" not in n.lower(),
}


def new_code():
    """XXXX-XXXX-XXXX-XXXX (16 characters)."""
    raw = "".join(secrets.choice(ALPHABET) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def clean(code):
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def code_hash(code):
    return hashlib.sha256(clean(code).encode()).hexdigest()


# ---------------------------------------------------------------- GitHub (the files)

def _github(path, raw=False):
    """Ask GitHub's API (with the website's token). raw: follow nothing, return (status, headers, body)."""
    token = current_app.config.get("GITHUB_TOKEN") or ""
    repo = current_app.config.get("DESKTOP_REPO") or ""
    if not token or not repo:
        abort(503, "The downloads aren't set up yet: the website needs DESKTOP_REPO and GITHUB_TOKEN.")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}{path}", headers={
        "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28",
        "Accept": "application/octet-stream" if raw else "application/vnd.github+json",
        "User-Agent": "CountWell-One"})

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: D401 - keep GitHub's redirect for the caller
            return None

    opener = urllib.request.build_opener(NoRedirect) if raw else urllib.request.build_opener()
    try:
        res = opener.open(req, timeout=20)
        return res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() if e.fp else b""


_releases_cache = {"at": 0.0, "data": None}


def releases():
    """The repository's latest releases (newest first), kept 60 seconds."""
    if _releases_cache["data"] is not None and time.time() - _releases_cache["at"] < 60:
        return _releases_cache["data"]
    status, _, body = _github("/releases?per_page=30")
    if status in (401, 403):
        abort(503, "GitHub refused the website's token: check GITHUB_TOKEN (Contents: Read-only on the repository).")
    if status == 404:
        abort(503, "GitHub can't find the repository: check DESKTOP_REPO (owner/repository) and that the token may read it.")
    if status != 200:
        abort(502, "GitHub didn't answer. Try again in a minute.")
    data = [r for r in json.loads(body or b"[]") if not r.get("draft")]
    _releases_cache.update(at=time.time(), data=data)
    return data


def find_asset(name=None, match=None):
    """The newest release file with this exact name (or that `match` accepts)."""
    for rel in releases():
        for asset in rel.get("assets", []):
            n = asset.get("name", "")
            if (name and n == name) or (match and match(n)):
                return asset, rel
    return None, None


def asset_location(asset):
    """GitHub's short-lived address of the file itself (the browser or the app downloads from there)."""
    status, headers, body = _github(f"/releases/assets/{asset['id']}", raw=True)
    location = headers.get("Location") or headers.get("location")
    if status in (301, 302, 303, 307, 308) and location:
        return location, None
    if status == 200:
        return None, body
    abort(502, "GitHub didn't give the file. Try again in a minute.")


# ---------------------------------------------------------------- the page

def _who():
    """(user, None) when the signed-in person may download, else (user or None, "signin" | "no")."""
    from flask_login import current_user

    from app.utils import desktop_seats

    try:
        user = current_user if current_user.is_authenticated else None
    except Exception:  # noqa: BLE001
        user = None
    if user is None or getattr(user, "kind", "") != "business":
        return None, "signin"
    if not desktop_seats.may_use(user):
        return user, "no"
    return user, None


def _refuse(why):
    if why == "signin":
        return redirect(url_for("auth.login", next=request.path))
    abort(404)                                   # not given a code, or not paid: nothing about downloads


@bp.route(f"{BUSINESS_PREFIX}/download")
def page():
    user, why = _who()
    if why:
        return _refuse(why)
    return _page()


def _page(problem=None):
    """The two installers (and why one can't be downloaded, if so)."""
    latest = None
    if not problem:
        try:
            rel = releases()[0] if releases() else None
            latest = {"version": (rel.get("tag_name") or "").lstrip("v"), "date": (rel.get("published_at") or "")[:10]} if rel else None
            if rel is None:
                problem = "No version is published yet. Try again later, or ask CountWell One."
        except HTTPException as e:
            problem = e.description
        except Exception:  # noqa: BLE001
            problem = "GitHub didn't answer. Try again in a minute."
    return render_template("downloads.html", latest=latest, problem=problem)


@bp.route(f"{BUSINESS_PREFIX}/download/<kind>")
def file(kind):
    from app.utils import desktop_seats

    if kind not in FILES:
        abort(404)
    user, why = _who()
    if why:
        return _refuse(why)
    try:
        asset, _ = find_asset(name=DOWNLOAD_NAME) if kind == "setup" else (None, None)
        if asset is None:                                  # a release made before cwo.exe existed
            asset, _ = find_asset(match=FILES[kind])
    except HTTPException as e:                             # GitHub not set up or not answering: say so on the page
        return _page(problem=e.description), 503
    if asset is None:
        return _page(problem="That installer isn't published yet. Try again later, or ask CountWell One."), 404
    seat = desktop_seats.seat_of(user)
    seat.uses, seat.last_used_at = (seat.uses or 0) + 1, utcnow()     # how often it was downloaded
    db.session.commit()
    location, body = asset_location(asset)
    if location:
        return redirect(location)
    return Response(body, mimetype="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{asset["name"]}"'})


@bp.route("/desktop/updates/<path:name>")
def updates(name):
    """The update feed of installed apps (Velopack): a file of the newest release that has it."""
    name = name.rsplit("/", 1)[-1]
    if not name or name.startswith(".") or len(name) > 200:
        abort(404)
    asset, _ = find_asset(name=name)
    if asset is None:
        abort(404)
    location, body = asset_location(asset)
    if name.endswith(".json") or name == "RELEASES":
        # the list of versions: small, given here (fetched from GitHub's address when it sent one)
        if location:
            with urllib.request.urlopen(urllib.request.Request(location, headers={"User-Agent": "CountWell-One"}),
                                        timeout=20) as res:
                body = res.read()
        return Response(body, mimetype="application/json" if name.endswith(".json") else "text/plain",
                        headers={"Cache-Control": "no-store"})
    if location:
        return redirect(location)
    return Response(body, mimetype="application/octet-stream")
