"""Who works in which branch, and switching branches (app/utils/branches.py). A person has one User row per branch;
the first (person_id empty) is their account: it signs in and holds the password and photo, the others point at it.
Each row has its own role. Switching branch signs in as their row there. Company administrators work in every branch
(their row is made on first visit); others never see branches they don't work in."""
from flask import g, redirect, request, session, url_for
from flask_login import current_user, login_user

from app.extensions import db
from app.models import Business, Role, User

SESSION_KEY = "branch_from"          # the account the session started with (to check a switch is the same person)


def family_ids(business):
    """The company and all its branches (ids): one username per person across them."""
    company = business.company if business is not None else None
    if company is None or not company.id:
        return [business.id] if business is not None and business.id else []
    return [company.id] + [b.id for b in Business.query.with_entities(Business.id).filter_by(parent_id=company.id)]


def find_account(company, username):
    """The sign-in row for this username in the company (in any branch), or None."""
    username = User.normalize_username(username)
    rows = User.query.filter(User.business_id.in_(family_ids(company)), User.username == username).all()
    accounts = [u for u in rows if u.person_id is None]
    if accounts:
        return accounts[0]
    return rows[0].account if rows else None


def is_company_admin(account):
    return account.role == Role.ADMIN and not account.business.is_branch


def places(user):
    """[(branch, row or None)] where this person may work, main branch first. None = an administrator's row that
    will be made when they first go in."""
    account = user.account
    if not account.is_active_account:
        return []
    company = account.business.company
    rows = {r.business_id: r for r in account.rows() if r.is_active_account}
    if is_company_admin(account):
        from app.utils.branches import every
        return [(b, rows.get(b.id)) for b in every(company)]
    from app.utils.branches import every
    return [(b, rows[b.id]) for b in every(company) if b.id in rows]


def row_in(user, branch):
    """This person's row in the branch, made for a company administrator the first time. None = not allowed."""
    for place, row in places(user):
        if place.id != branch.id:
            continue
        if row is not None:
            if row.role != Role.ADMIN and is_company_admin(user.account):
                row.role = Role.ADMIN
            return row
        account = user.account
        row = User(business_id=branch.id, username=account.username, full_name=account.full_name, email=account.email,
                   phone=account.phone, role=Role.ADMIN, person_id=account.id, password_hash=account.password_hash,
                   must_change_password=False, timezone=account.timezone, photo_version=account.photo_version)
        db.session.add(row)
        db.session.flush()
        copy_photo(account, [row])
        return row
    return None


def go(user, branch):
    """Work in that branch now: the session becomes the person's row there. Returns the row, or None if not allowed."""
    row = row_in(user, branch)
    if row is None:
        return None
    db.session.commit()
    if row.id != current_user.id:
        login_user(row)
    session["branch_chosen"] = True
    return row


def needs_choice(user):
    """After signing in: more than one branch to choose from."""
    return len(places(user)) > 1


def copy_photo(source, rows):
    """The same profile photo on the person's other rows (the stored file is shared, not copied)."""
    from app.utils.blobstore import raw

    ref = db.session.query(raw(User.photo)).filter(User.id == source.id).scalar()
    ids = [r.id for r in rows if r.id != source.id]
    if ids:
        User.query.filter(User.id.in_(ids)).update({User.photo: ref, User.photo_version: source.photo_version},
                                                   synchronize_session=False)


def sync_person(user, photo=False):
    """After a change to the profile: the same name, email, phone and time zone (and photo) on every row."""
    rows = [r for r in user.rows() if r.id != user.id]
    for r in rows:
        r.full_name, r.email, r.phone, r.timezone = user.full_name, user.email, user.phone, user.timezone
        r.must_change_password = user.must_change_password if r.person_id is None else False
    if photo:
        db.session.flush()
        copy_photo(user, rows)


def before_delete(user):
    """A row is about to be deleted: if it is the account, another of the person's rows takes over signing in."""
    if user.person_id is not None:
        return
    others = User.query.filter(User.person_id == user.id).order_by(User.id).all()
    if not others:
        return
    heir = others[0]
    heir.person_id = None
    for r in others[1:]:
        r.person_id = heir.id


def link(account, branch, role):
    """Someone who already works in another branch now also works in this one (same username and password)."""
    existing = User.query.filter_by(business_id=branch.id, person_id=account.id).first()
    if existing is not None:
        existing.role, existing.is_active_account = role, True
        return existing
    row = User(business_id=branch.id, username=account.username, full_name=account.full_name, email=account.email,
               phone=account.phone, role=role, person_id=account.id, password_hash=account.password_hash,
               must_change_password=False, timezone=account.timezone, photo_version=account.photo_version)
    db.session.add(row)
    db.session.flush()
    copy_photo(account, [row])
    return row


def person_by_email(business, email):
    """The account of someone in another branch of this company with this email (to work here too), or None."""
    email = (email or "").strip().lower()
    if not email:
        return None
    ids = [i for i in family_ids(business) if i != business.id]
    if not ids:
        return None
    row = User.query.filter(User.business_id.in_(ids), db.func.lower(User.email) == email).first()
    return row.account if row is not None else None


BRANCH_ARG = "cw_b"


def with_branch(link, business_id):
    """A notification's link, marked with its branch when the business has branches (?cw_b=nyamata): opening it
    takes the person to that branch first, so S-INV-12 is Nyamata's S-INV-12 and not the main branch's."""
    if not link or not business_id:
        return link
    business = db.session.get(Business, business_id)
    if business is None:
        return link
    company = business.company
    if not business.is_branch and not Business.query.filter_by(parent_id=company.id).first():
        return link
    joiner = "&" if "?" in link else "?"
    if "#" in link:
        base, frag = link.split("#", 1)
        return f"{base}{'&' if '?' in base else '?'}{BRANCH_ARG}={business.branch_key}#{frag}"
    return f"{link}{joiner}{BRANCH_ARG}={business.branch_key}"


def my_places():
    """places() of the signed-in person, once per request (the top bar and the Switch branch pop-up)."""
    if not current_user or not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
        return []
    cache = request.environ                     # (this request only: `g` can outlive a request)
    if "cw.places" not in cache:
        cache["cw.places"] = places(current_user)
    return cache["cw.places"]


def register(app):
    app.jinja_env.globals.update(branch_places=my_places)
    @app.before_request
    def check_branch():
        """The signed-in row must still be allowed in its branch (an administrator who stopped being one, an account
        switched off …); and someone with several branches chooses one after signing in."""
        if not current_user.is_authenticated or getattr(current_user, "kind", "") != "business":
            return None
        if request.endpoint in (None, "static") or (request.endpoint or "").startswith(("auth.", "api.", "media.", "i18n.")):
            return None
        user = current_user._get_current_object()
        if user.person_id is not None and user.role == Role.ADMIN and not is_company_admin(user.account):
            from app.routes.business.auth.routes import _sign_out
            _sign_out()
            return redirect(url_for("auth.login"))
        if request.environ.get("cw.bridged"):
            return None                 # a page run for the desktop app (api/bridge.py): it is in its branch already
        wanted = request.args.get(BRANCH_ARG)
        if wanted and request.method == "GET":                 # a link from a notification: go to its branch first
            from app.utils.branches import find as find_branch
            branch = find_branch(user.business.company, wanted)
            if branch is not None and branch.id != user.business_id:
                go(user, branch)
            args = request.args.to_dict(flat=False)
            args.pop(BRANCH_ARG, None)
            from urllib.parse import urlencode
            query = urlencode(args, doseq=True)
            return redirect(request.path + (f"?{query}" if query else ""))
        if request.endpoint in ("branches.choose", "branches.go") or session.get("branch_chosen"):
            return None
        if g.get("url_biz") is None:
            return None
        if needs_choice(user):
            return redirect(url_for("branches.choose", next=request.full_path if request.method == "GET" else None))
        session["branch_chosen"] = True
        return None
