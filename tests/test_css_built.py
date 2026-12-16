"""The built stylesheets (public/static/css/app.css, personal.css) have every colour class the pages use.

They are built ahead of time from the templates (tools/build_css.mjs, or npm run build:css). A colour class added to
a template without building again shows nothing at all — on 9 December the personal pages' blue became teal in the
templates only, and the Add buttons and the chosen filter turned invisible (white text, no background)."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(__file__))
COLOUR = re.compile(r"(?<![\w:\]-])((?:[a-z-]+:)*(?:bg|text|border|ring|from|to|via|fill|stroke|divide|outline|shadow)"
                    r"-(?:slate|gray|zinc|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|"
                    r"purple|fuchsia|pink|rose)-\d{2,3}(?:/\d{1,3})?)(?![\w-])")


def _classes(folder):
    found = set()
    for base, _, files in os.walk(os.path.join(ROOT, folder)):
        for name in files:
            if name.endswith((".html", ".js")):
                with open(os.path.join(base, name), encoding="utf-8") as f:
                    found |= set(COLOUR.findall(f.read()))
    return found


def _escaped(cls):
    return re.sub(r"([:/.\[\]%])", r"\\\1", cls)


def test_every_colour_the_personal_pages_use_is_built():
    with open(os.path.join(ROOT, "public/static/css/personal.css"), encoding="utf-8") as f:
        css = f.read()
    missing = sorted(c for c in _classes("app/templates/personal") if "." + _escaped(c) not in css)
    assert not missing, f"Build the CSS again (npm run build:css): missing in personal.css: {missing}"


def test_every_colour_the_business_pages_use_is_built():
    with open(os.path.join(ROOT, "public/static/css/app.css"), encoding="utf-8") as f:
        css = f.read()
    pages = set()
    for folder in ("app/templates/business", "app/templates/platform", "app/templates/auth"):
        pages |= _classes(folder)
    missing = sorted(c for c in pages if "." + _escaped(c) not in css)
    assert not missing, f"Build the CSS again (npm run build:css): missing in app.css: {missing}"


def test_no_typing_box_is_under_16px_on_phones():
    """iPhone Safari zooms the whole page in when a box under 16px is tapped: the form runs off the screen and the
    cursor is drawn away from the text (seen on 10 December in CountWell Personal). Every stylesheet says 16px on
    phones."""
    for path in ("public/static/css/app.css", "public/static/css/landing.css", "app/templates/personal/_base.html"):
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            text = f.read()
        assert re.search(r"select,\s*textarea\s*\{\s*font-size:\s*16px\s*!important", text), path
