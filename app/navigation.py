"""Sidebar modules: one place that decides order, icon, URL and who can see each page."""
from app.models.business.user import Role

# key = blueprint name; group starts a new section (a divider is drawn before it)
NAV = [
    # auditors (Role.AUDITOR): this one page and nothing else
    {"key": "audit_jobs", "label": "Audit jobs", "icon": "audit", "min_role": Role.AUDITOR, "only": Role.AUDITOR,
     "group": 1},
    {"key": "dashboard", "label": "Dashboard", "icon": "dashboard", "min_role": Role.MANAGER, "group": 1},
    {"key": "sales", "label": "Orders", "icon": "cart", "min_role": Role.STAFF, "group": 1},
    {"key": "partners", "label": "Customers", "icon": "user", "min_role": Role.STAFF, "group": 1},
    {"key": "stock", "label": "Stock", "icon": "box", "min_role": Role.STAFF, "group": 1},
    # only when Settings → Manufacturing is on (the company's setting): recipes, Make, what was made
    {"key": "manufacture", "label": "Manufacture", "icon": "factory", "min_role": Role.MANAGER, "group": 1,
     "when": "manufacturing"},
    {"key": "finance", "label": "Finance", "icon": "wallet", "min_role": Role.MANAGER, "group": 1},   # managers: view, expenses, rental money
    # only while the business has the AI suggests feature (app/utils/features.py): managers and administrators
    {"key": "insights", "label": "AI suggests", "icon": "sparkle", "min_role": Role.MANAGER, "group": 1,
     "when": "ai_suggests"},
    # Business reports (managers and up) and work reports (everyone) on one page with two tabs
    {"key": "reports", "label": "Reports", "icon": "chart", "min_role": Role.VIEW_ONLY, "group": 1,
     "also": ("workreports",)},
    # everyone: their tasks for the day; managers and administrators also give tasks and see their team's
    {"key": "todo", "label": "To do", "icon": "todo", "min_role": Role.VIEW_ONLY, "group": 1},
    {"key": "employees", "label": "Team", "icon": "people", "min_role": Role.MANAGER, "group": 2},
    {"key": "org", "label": "Org chart", "icon": "org", "min_role": Role.VIEW_ONLY, "group": 2},
    {"key": "documents", "label": "Documentation", "icon": "folder", "min_role": Role.VIEW_ONLY, "group": 2},
    # Surveys (managers and up) and audits (administrators) on one page with two tabs
    {"key": "surveys", "label": "Surveys", "icon": "survey", "min_role": Role.MANAGER, "group": 2, "also": ("audits",)},
    {"key": "notes", "label": "Notes", "icon": "note", "min_role": Role.VIEW_ONLY, "group": 3},
    {"key": "settings", "label": "Settings", "icon": "settings", "min_role": Role.MANAGER, "group": 3},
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
