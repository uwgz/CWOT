"""Branches: each is its own Business row (parent_id = the company), so stock, sales, money and people never mix.
The company row is the main branch and keeps the sign-in address; a branch's username has "~" so no address
matches it. Business.branch_limit (empty = FREE_BRANCHES) caps them."""
import re

from app.extensions import db
from app.models import Business

FREE_BRANCHES = 2
SLUG_RE = re.compile(r"^[a-z0-9]{2,20}$")
# A branch's short name can't be one of the app's page names (the same rule as business usernames)
RESERVED = frozenset({"main", "all", "sales", "stock", "finance", "dashboard", "settings", "reports", "employees",
                      "documents", "notes", "surveys", "messages", "notifications", "branch", "branches", "new"})


class BranchError(ValueError):
    pass


def limit(company):
    return company.branch_limit or FREE_BRANCHES


def branches(company):
    """The company's other branches (not the main one), by name."""
    return Business.query.filter_by(parent_id=company.id).order_by(Business.branch_name).all()


def every(company):
    """[main, branch, branch …]."""
    return [company] + branches(company)


def used(company):
    return 1 + Business.query.filter_by(parent_id=company.id).count()


def can_add(company):
    return used(company) < limit(company)


def slug_of(text):
    """'Nyamata Shop' -> 'nyamatashop' (the short name, suggested from the name)."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())[:20]


def _clean(name, slug, company, branch=None):
    name = " ".join((name or "").split())
    if len(name) < 2 or len(name) > 40:
        raise BranchError("Give the branch a name of 2 to 40 letters, e.g. Nyamata.")
    slug = (slug or slug_of(name)).strip().lower()
    if not SLUG_RE.match(slug):
        raise BranchError("The short name is 2 to 20 letters or numbers, with no spaces, e.g. nyamata.")
    if slug in RESERVED:
        raise BranchError(f"'{slug}' can't be a branch's short name. Choose another one.")
    taken = {company.branch_key} | {b.branch_key for b in branches(company) if branch is None or b.id != branch.id}
    if branch is not None and branch.id == company.id:          # renaming the main branch
        taken.discard(company.branch_key)
    if slug in taken:
        raise BranchError(f"Another branch is already called '{slug}'.")
    return name, slug


def create(company, *, name, slug=None, address=None, phone=None):
    """A new, empty branch. The caller commits."""
    if company.is_branch:
        raise BranchError("Branches are created from the main business.")
    if not can_add(company):
        raise BranchError(f"{company.name} already has {limit(company)} branches, all it may have now. "
                          "To add more, contact CountWellOne.")
    name, slug = _clean(name, slug, company)
    branch = Business(
        name=company.name, username=f"~{company.id}~{slug}", parent_id=company.id, branch_name=name, branch_slug=slug,
        currency=company.currency, currency_confirmed_at=company.currency_confirmed_at, timezone=company.timezone,
        country=company.country, vat_registered=company.vat_registered, tax_added=company.tax_added, receipt_footer=company.receipt_footer,
        tax_id=company.tax_id, contact_email=company.contact_email,
        contact_address=(address or "").strip()[:255] or None, contact_phone=(phone or "").strip()[:40] or None,
        is_active=True,
    )
    db.session.add(branch)
    db.session.flush()
    return branch


def rename(company, branch, *, name, slug=None, address=None, phone=None):
    """Change a branch's name, short name, address and phone (the main branch too). The caller commits."""
    name, slug = _clean(name, slug, company, branch)
    branch.branch_name, branch.branch_slug = name, slug
    if branch.is_branch:
        branch.username = f"~{company.id}~{slug}"
    branch.contact_address = (address or "").strip()[:255] or None
    branch.contact_phone = (phone or "").strip()[:40] or None
    return branch


def find(company, slug):
    """The company's branch with this short name (the main one too), or None."""
    slug = (slug or "").strip().lower()
    if slug == company.branch_key:
        return company
    return next((b for b in branches(company) if b.branch_key == slug), None)


def delete(company, branch):
    """Delete a branch and everything in it, for good. The main branch can't be deleted. The caller commits."""
    from app.routes.platform.business.accounts import delete_business

    if branch.id == company.id or branch.parent_id != company.id:
        raise BranchError("The main branch can't be deleted.")
    from app.models import User
    from app.utils.branch_access import before_delete
    for user in User.query.filter_by(business_id=branch.id).all():     # someone whose sign-in row is here keeps
        before_delete(user)                                             # signing in with their row in another branch
    db.session.flush()
    return delete_business(branch)
