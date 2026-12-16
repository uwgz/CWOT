"""List the English texts the pages show, to fill app/translations/*.json.

    python tools/i18n_strings.py                     # every text
    python tools/i18n_strings.py --missing fr        # those French lacks
    python tools/i18n_strings.py --only sales stock  # only files whose path contains these

From template HTML (as app/utils/i18n.py cuts it), template helper arguments, and Python (form labels, messages,
flash(), menu names)."""
import ast
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("i18n", os.path.join(ROOT, "app", "utils", "i18n.py"))
i18n = importlib.util.module_from_spec(spec)
spec.loader.exec_module(i18n)

LITERAL = re.compile(r"'((?:[^'\\\\]|\\\\.)*)'|\"((?:[^\"\\\\]|\\\\.)*)\"")
JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
HELPER_ARGS = re.compile(r"""\b(?:label|help|placeholder|title|sub|text|empty)\s*=\s*(['"])((?:(?!\1).)*[A-Za-z](?:(?!\1).)*)\1""")
CALLS = re.compile(r"""\b(?:_m|_|modal_head|card_head|hint_box|empty_state)\(\s*(['"])((?:(?!\1).)+)\1(?:\s*,\s*(['"])((?:(?!\3).)+)\3)?""")


def template_texts(path):
    src = open(path, encoding="utf-8").read()
    out = []
    # the data parts (outside {{ }} {% %} {# #}), cut the same way as at run time
    state = i18n.new_state()
    for part in JINJA.split(src):
        for kind, value in i18n.split_template_text(part, state):
            if kind != "raw":
                out.append(value)
    for m in HELPER_ARGS.finditer(src):
        out.append(m.group(2))
    for expr in re.findall(r"\{\{(.*?)\}\}|\{%(.*?)%\}", src, re.S):
        for lit in LITERAL.findall(expr[0] or expr[1]):
            text = (lit[0] or lit[1]).strip()
            if re.search(r"[A-Za-z]{3,}", text) and (" " in text or text[:1].isupper()) and not re.search(r"[\[\]:/_=]|\b(?:text|bg|px|py|mt|mb|ml|mr|flex|grid|rounded|border|size)-", text) \
                    and not text.endswith((".html", ".index")):
                out.append(text)
    for m in CALLS.finditer(src):
        out.append(m.group(2))
        if m.group(4):
            out.append(m.group(4))
    return out


FORM_FIELDS = {"StringField", "IntegerField", "DecimalField", "DateField", "SelectField", "BooleanField", "TextAreaField",
               "PasswordField", "EmailField", "MoneyField", "HiddenField", "RadioField", "FileField", "TelField",
               "SubmitField", "FloatField", "SelectMultipleField"}
MESSAGE_CALLS = {"flash", "DataRequired", "InputRequired", "Length", "NumberRange", "Email", "Optional", "ValidationError",
                 "SaleError", "RentalError", "TransactionError", "StockError", "FinanceError", "EmployeeError", "abort", "lazy_", "_"}


def python_texts(path):
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except SyntaxError:
        return []
    out = []

    def text_of(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):                 # f"…{x}…" -> "…{x}…" (a pattern)
            parts = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    parts.append(str(v.value))
                elif isinstance(v, ast.FormattedValue):
                    inner = v.value
                    name = inner.id if isinstance(inner, ast.Name) else (inner.attr if isinstance(inner, ast.Attribute) else "x")
                    parts.append("{" + name + "}")
            return "".join(parts)
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
            if name in FORM_FIELDS and node.args:
                t = text_of(node.args[0])
                if t:
                    out.append(t)
            if name in MESSAGE_CALLS:
                for a in node.args[:1]:
                    t = text_of(a)
                    if t:
                        out.append(t)
            for kw in node.keywords:
                if kw.arg in ("message", "page_title", "page_detail", "label", "description") or (name in FORM_FIELDS and kw.arg == "choices"):
                    if isinstance(kw.value, (ast.List, ast.Tuple)):
                        for el in kw.value.elts:
                            if isinstance(el, ast.Tuple) and len(el.elts) == 2:
                                t = text_of(el.elts[1])
                                if t:
                                    out.append(t)
                    else:
                        t = text_of(kw.value)
                        if t:
                            out.append(t)
        if isinstance(node, ast.Dict):                      # navigation: {"label": "Sales", ...}
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value in ("label", "title", "text", "detail"):
                    t = text_of(v)
                    if t:
                        out.append(t)
    return out


def collect(only=()):
    found = {}

    def add(text, where):
        key = " ".join(str(text).split())
        if not key or not re.search(r"[A-Za-z]{2,}", key) or key.startswith(("http", "/", "#")) or re.fullmatch(r"[\w.\-]+@[\w.\-]+", key):
            return
        found.setdefault(key, where)

    for base, _, files in os.walk(os.path.join(ROOT, "app")):
        for f in sorted(files):
            path = os.path.join(base, f)
            rel = os.path.relpath(path, ROOT)
            if only and not any(o in rel for o in only):
                continue
            if f.endswith(".html"):
                for t in template_texts(path):
                    add(t, rel)
            elif f.endswith(".py") and "/translations/" not in rel:
                for t in python_texts(path):
                    add(t, rel)
    return found


def main(argv):
    missing = None
    only = []
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--missing":
            missing = args.pop(0)
        elif a == "--only":
            only = args
            break
    found = collect(only)
    if missing:
        try:
            have = json.load(open(os.path.join(ROOT, "app", "translations", f"{missing}.json"), encoding="utf-8"))
        except FileNotFoundError:
            have = {}
        have = {" ".join(k.split()) for k in have}
        found = {k: v for k, v in found.items() if k not in have}
    for text, where in found.items():
        print(f"{where}\t{text}")
    print(f"# {len(found)} texts", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
