"""Sidebar modules: one place that decides order, icon, URL and who can see each page."""
from app.models.business.user import Role

# Like YouTube's menu: a few pages on their own at the top, then sections that open and close (▾), Settings at the
# bottom. section: which one a page is in (None = on its own); group changes draw a divider.
SECTIONS = {"business": ("Business", "office"), "people": ("People", "person_card"), "files": ("Files", "file")}
NAV_CLOSED_COOKIE = "cw-nav-closed"     # the sections someone closed: "business,files"

NAV = [
    # auditors (Role.AUDITOR): this one page and nothing else
    {"key": "audit_jobs", "label": "Audit jobs", "icon": "audit", "min_role": Role.AUDITOR, "only": Role.AUDITOR,
     "section": None, "group": 1},
    {"key": "dashboard", "label": "Dashboard", "icon": "dashboard", "min_role": Role.MANAGER, "section": None,
     "group": 1},
    # only while the business has the AI suggests feature (app/utils/features.py): managers and administrators
    {"key": "insights", "label": "AI suggests", "icon": "sparkle", "min_role": Role.MANAGER, "section": None,
     "group": 1, "when": "ai_suggests"},
    {"key": "sales", "label": "Orders", "icon": "cart", "min_role": Role.STAFF, "section": "business", "group": 2},
    {"key": "partners", "label": "Customers", "icon": "user", "min_role": Role.STAFF, "section": "business", "group": 2},
    {"key": "stock", "label": "Stock", "icon": "box", "min_role": Role.STAFF, "section": "business", "group": 2},
    # only when Settings → Manufacturing is on (the company's setting): recipes, Make, what was made
    {"key": "manufacture", "label": "Manufacture", "icon": "factory", "min_role": Role.MANAGER, "section": "business",
     "group": 2, "when": "manufacturing"},
    # managers: view, expenses, rental money
    {"key": "finance", "label": "Finance", "icon": "wallet", "min_role": Role.MANAGER, "section": "business", "group": 2},
    # Business reports (managers and up) and work reports (everyone) on one page with two tabs
    {"key": "reports", "label": "Reports", "icon": "chart", "min_role": Role.VIEW_ONLY, "section": "business", "group": 2,
     "also": ("workreports",)},
    # everyone: their tasks for the day; managers and administrators also give tasks and see their team's
    {"key": "todo", "label": "To do", "icon": "todo", "min_role": Role.VIEW_ONLY, "section": "people", "group": 2},
    {"key": "employees", "label": "Team", "icon": "people", "min_role": Role.MANAGER, "section": "people", "group": 2},
    {"key": "org", "label": "Org chart", "icon": "org", "min_role": Role.VIEW_ONLY, "section": "people", "group": 2},
    # Surveys (managers and up) and audits (administrators) on one page with two tabs
    {"key": "surveys", "label": "Surveys", "icon": "survey", "min_role": Role.MANAGER, "section": "people", "group": 2,
     "also": ("audits",)},
    {"key": "documents", "label": "Documentation", "icon": "folder", "min_role": Role.VIEW_ONLY, "section": "files",
     "group": 2},
    {"key": "notes", "label": "Notes", "icon": "note", "min_role": Role.VIEW_ONLY, "section": "files", "group": 2},
    {"key": "settings", "label": "Settings", "icon": "settings", "min_role": Role.MANAGER, "section": None, "group": 3},
]

NAV_BY_KEY = {item["key"]: item for item in NAV}


def visible_nav(user):
    """Items this user may open, with a divider flag where the group changes."""
    items, last_group = [], None
    for item in NAV:
        if not user.has_role(item["min_role"]) or (item.get("only") and user.role != item["only"]):
            continue
        if item.get("when") and not getattr(user.business.company, item["when"], False):
            continue
        endpoint = f"{item['key']}.index"
        if item["key"] == "reports" and not user.has_role(Role.MANAGER):
            endpoint = "workreports.index"                  # staff: only their work reports
        entry = dict(item, endpoint=endpoint, blueprints=(item["key"],) + item.get("also", ()),
                     divider=last_group is not None and item["group"] != last_group)
        items.append(entry)
        last_group = item["group"]
    return items


def nav_blocks(items, closed=(), badges=None):
    """The sidebar as drawn: single pages, and sections {"section", "label", "icon", "pages", "closed", "dot"}.
    A section with one page shows just that page; the one holding the open page never starts closed."""
    blocks, badges = [], badges or {}
    for item in items:
        key = item.get("section")
        last = blocks[-1] if blocks else None
        if key and last is not None and last.get("section") == key:
            last["pages"].append(item)
        elif key:
            label, icon = SECTIONS[key]
            blocks.append({"section": key, "label": label, "icon": icon, "pages": [item], "divider": item["divider"]})
        else:
            blocks.append(item)
    out = []
    for b in blocks:
        if "pages" in b and len(b["pages"]) == 1:
            out.append(b["pages"][0])
            continue
        if "pages" in b:
            b["closed"] = b["section"] in closed
            b["dot"] = any(badges.get(i["key"]) for i in b["pages"])
        out.append(b)
    return out
