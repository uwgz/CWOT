"""Every website form the Windows app sends through the bridge (act / webAction in desktop/app/src) is allowed there:
nothing the app shows answers "This isn't available in the desktop app"."""
import glob
import os
import re

from app.routes.api.bridge import ACCOUNT, ALLOWED

ROOT = os.path.join(os.path.dirname(__file__), "..", "desktop", "app", "src")
CALL = re.compile(r"""\b(?:act|webAction)\(\s*([`"'])([^`"']+)\1""")


def samples(path):
    """'sales/${ref}/edit' -> a few real-looking addresses ('sales/S-INV-01/edit', 'sales/1/edit', 'sales/0f0f/edit')."""
    out = [re.sub(r"\$\{[^}]+\}", v, path) for v in ("1", "S-INV-01", "0f0f", "sale")]
    return out + [re.sub(r"\$\{[^}]+\}", "sale", path, count=1).replace("${id}", "1")]


def test_every_desktop_action_is_allowed_by_the_bridge():
    found, refused = set(), []
    for name in glob.glob(os.path.join(ROOT, "**", "*.ts*"), recursive=True):
        for m in CALL.finditer(open(name, encoding="utf-8").read()):
            path = m.group(2)
            if path.startswith("${"):
                continue                        # (built from a variable: checked where it is made)
            found.add(path)
            if path not in ACCOUNT and not any(any(p.match(s) for p in ALLOWED) for s in samples(path)):
                refused.append(f"{path} ({os.path.basename(name)})")
    assert len(found) > 60 and not refused, refused


def test_the_desktop_return_reasons_are_the_websites():
    import json

    from app.routes.business.stock.returns import REASONS

    text = open(os.path.join(ROOT, "pages", "sales", "Returns.tsx"), encoding="utf-8").read()
    listed = json.loads(re.search(r"const RETURN_REASONS = (\[[^\]]*\]);", text).group(1))
    assert tuple(listed) == REASONS
