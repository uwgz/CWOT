"""English and French. Code and data are English; languages only change what people read.

  - Template text between tags is translated automatically (AutoTranslate); <script>, <style> and data are not.
  - Python text uses _("…") (lazy_("…") for form labels).
  - Catalogs: app/translations/<code>.json, {"English": "translation"}, with {name} placeholders. Missing: English.

The language is a cookie ("lang", a year) per device; no cookie means English."""
import json
import os
import re
from html import unescape

from markupsafe import Markup, escape

LANGUAGES = {"en": "English", "fr": "Français"}
DEFAULT = "en"
COOKIE = "lang"
COOKIE_DAYS = 365
_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "translations")
_catalogs = {}
_patterns = {}
_pattern_memo = {}                 # lang -> {text: its translation by a pattern, or None}: each text is matched once


def _load(lang):
    if lang not in _catalogs:
        path = os.path.join(_DIR, f"{lang}.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            data = {}
        _catalogs[lang] = {_norm(k): v for k, v in data.items() if v}
        for en, here in zip(MONTHS["en"] + SHORT_MONTHS["en"], MONTHS.get(lang, []) + SHORT_MONTHS.get(lang, [])):
            _catalogs[lang].setdefault(en, here)            # month names, also inside "0 of 5 paid for November 2026"
        pats = []
        for key, value in _catalogs[lang].items():
            if "{" in key:
                key, value = _number_repeats(key, value)
                names = re.findall(r"\{(\w+)\}", key)
                rx = re.escape(key)
                for n in names:
                    rx = rx.replace(re.escape("{" + n + "}"), f"(?P<{n}>.+?)", 1)
                try:
                    pats.append((len(re.sub(r"\{\w+\}", "", key)), re.compile("^" + rx + "$"), value))
                except re.error:                            # a broken entry never stops a page
                    continue
        # the most specific first: "{n} orders this month" before a "{x} month" that would also match it
        pats.sort(key=lambda p: -p[0])
        _patterns[lang] = [(rx, value) for _, rx, value in pats]
    return _catalogs[lang]


def _number_repeats(key, value):
    """ "Enter how much {x} should receive, in {x}." has two different {x}: the second becomes {x__2}, in the
    translation too (in the same order), so each keeps its own value."""
    for name in set(re.findall(r"\{(\w+)\}", key)):
        token = "{" + name + "}"
        if key.count(token) < 2:
            continue
        for text in ("key", "value"):
            parts = (key if text == "key" else value).split(token)
            joined = parts[0] + "".join(("{%s__%d}" % (name, i) if i > 1 else token) + part
                                        for i, part in enumerate(parts[1:], 1))
            if text == "key":
                key = joined
            else:
                value = joined
    return key, value


def reload():
    _catalogs.clear()
    _patterns.clear()
    _pattern_memo.clear()


def _norm(text):
    return " ".join(str(text).split())


def current():
    """The language of this request ("en" outside a request)."""
    try:
        from flask import g, has_request_context
    except ImportError:  # pragma: no cover
        return DEFAULT
    if not has_request_context():
        return DEFAULT
    return getattr(g, "lang", DEFAULT)


def translate(text, lang=None, **values):
    """The text in the language (or in English when there's no translation), with {values} filled in."""
    if text is None:
        return ""
    lang = lang or current()
    source = str(text)
    out = source
    if lang != DEFAULT and source.strip():
        catalog = _load(lang)
        key = _norm(source)
        found = catalog.get(key)
        if found is None:
            when = _MONTH_YEAR.match(key)
            if when:                                       # "November 2026"
                found = f"{catalog.get(when.group(1), when.group(1))} {when.group(2)}"
        if found is None:
            memo = _pattern_memo.setdefault(lang, {})
            if key in memo:                                # (a text seen before: no need to try every pattern)
                found = memo[key]
            else:
                for rx, value in _patterns[lang]:
                    m = rx.match(key)
                    if m:
                        parts = {k: _back(v, lang) for k, v in m.groupdict().items()}
                        try:
                            found = value.format(**parts)
                        except (KeyError, IndexError, ValueError):   # a broken translation: keep the English
                            found = None
                        break
                if len(memo) > 20000:
                    memo.clear()
                memo[key] = found
        if found is not None:
            out = found
    if values:
        try:
            out = out.format(**values)
        except (KeyError, IndexError, ValueError):
            pass
    return out


_SHORT_MONTH_YEAR = re.compile(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4})$")
_MONTH_YEAR = re.compile(r"^(January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})$")


def _back(value, lang):
    """A filled-in part of a pattern ("Rice" in "Rice is low"): translated too when it's a known word."""
    catalog = _load(lang)
    key = _norm(value)
    if key in catalog:
        return catalog[key]
    when = _MONTH_YEAR.match(key) or _SHORT_MONTH_YEAR.match(key)       # "November 2026", "Dec 2026"
    return f"{catalog.get(when.group(1), when.group(1))} {when.group(2)}" if when else value


def _(text, **values):
    return translate(text, **values)


def in_page_language(text):
    """For shared template pieces (_ui.html's asks_first, delete_with_confirmation): words they are given, in the
    page's language. Text already made by _m() (Markup) is translated and escaped already, so it is kept as it is."""
    if text is None or isinstance(text, Markup):
        return text
    return translate(text)


def _m(text, **values):
    """A sentence with HTML parts (bold names, a button): the sentence is translated and escaped, the values are
    escaped unless they are Markup — {{ _m('We sent a code to {email}.', email=bold(email)) }}."""
    return Markup(escape(translate(text))).format(**values)


def bold(value, cls="text-ink"):
    return Markup('<b class="{}">{}</b>').format(cls, value) if cls else Markup("<b>{}</b>").format(value)


def html(template, *values):
    return Markup(template).format(*values)


class LazyString:
    """For texts made when the app starts (form labels, validation messages): translated when shown."""

    __slots__ = ("source", "values")

    def __init__(self, source, **values):
        self.source, self.values = source, values

    def __str__(self):
        return translate(self.source, **self.values)

    def __html__(self):
        return escape(str(self))

    def __len__(self):
        return len(str(self))

    def __eq__(self, other):
        return str(self) == str(other)

    def __hash__(self):
        return hash(self.source)

    def __add__(self, other):
        return str(self) + str(other)

    def __radd__(self, other):
        return str(other) + str(self)

    def __mod__(self, other):
        return str(self) % other

    def format(self, *args, **kwargs):
        return str(self).format(*args, **kwargs)

    def __getattr__(self, name):           # str methods (lower, strip, startswith …)
        return getattr(str(self), name)

    def __repr__(self):
        return f"lazy_({self.source!r})"


def lazy_(text, **values):
    return LazyString(text, **values)


# ---- the template side ---------------------------------------------------------------------------

def auto_text(raw):
    """A piece of template text (HTML, possibly with &amp; …), in the page's language. English: unchanged."""
    lang = current()
    if lang == DEFAULT:
        return Markup(raw)
    key = _norm(unescape(raw))
    found = _load(lang).get(key)
    return Markup(escape(found)) if found is not None else Markup(raw)


TRANSLATED_ATTRS = ("placeholder", "title", "aria-label", "alt", "data-tip", "data-confirm", "data-confirm-text",
                    "data-confirm-ok", "data-loading", "content")
_ATTR = re.compile(r'(\s(?:%s)=")([^"{}<>]*[A-Za-z][^"{}<>]*)(")' % "|".join(re.escape(a) for a in TRANSLATED_ATTRS))


def auto_attr(raw):
    lang = current()
    if lang == DEFAULT:
        return Markup(raw)
    found = _load(lang).get(_norm(unescape(raw)))
    return Markup(escape(found)) if found is not None else Markup(raw)


def _has_words(text):
    return bool(re.search(r"[A-Za-z]{2,}", unescape(text)))


def split_template_text(data, state):
    """Split template HTML into ("text", s), ("attr", s) and ("raw", s); `state` carries over between pieces."""
    out = []

    def raw(s):
        if s:
            if out and out[-1][0] == "raw":
                out[-1] = ("raw", out[-1][1] + s)
            else:
                out.append(("raw", s))

    i, n = 0, len(data)
    while i < n:
        if state["in_tag"]:                                 # a tag that started in an earlier piece
            j = _tag_end(data, i, state)
            if j is None:
                _tag_part(data[i:], state["tag_text"], state, out, raw); state["tag_text"] += data[i:]; return out
            _tag_part(data[i:j + 1], state["tag_text"], state, out, raw); state["tag_text"] += data[i:j + 1]
            _closed_tag(state["tag_text"], state)
            i = j + 1
            continue
        j = data.find("<", i)
        text = data[i:] if j == -1 else data[i:j]
        if text:
            if state["script"] or not _has_words(text):
                raw(text)
            else:
                core = text.strip()
                raw(text[:len(text) - len(text.lstrip())])
                out.append(("text", core))
                raw(text[len(text.rstrip()):])
        if j == -1:
            break
        state["quote"] = None
        k = _tag_end(data, j + 1, state)
        if k is None:                                       # the tag goes on after a {{ … }}
            state["in_tag"], state["tag_text"] = True, data[j:]
            _tag_part(data[j:], data[j:], state, out, raw)
            return out
        tag = data[j:k + 1]
        _tag_part(tag, tag, state, out, raw)
        _closed_tag(tag, state)
        i = k + 1
    return out


def _tag_part(part, tag_start, state, out, raw):
    """A tag (or part of one): its translatable attribute values become ("attr", …)."""
    if state["script"] or (re.match(r"<\s*(script|style|meta|link)\b", tag_start, re.I)
                           and 'name="description"' not in tag_start):
        raw(part)
        return
    pos = 0
    for m in _ATTR.finditer(part):
        raw(part[pos:m.start(2)])
        out.append(("attr", m.group(2)))
        pos = m.end(2)
    raw(part[pos:])


def _tag_end(data, i, state):
    """Where the tag that is open ends (index of ">"), or None if it goes past this piece."""
    while i < len(data):
        c = data[i]
        if state["quote"]:
            if c == state["quote"]:
                state["quote"] = None
        elif c in "\"'":
            state["quote"] = c
        elif c == ">":
            return i
        i += 1
    return None


def _closed_tag(tag, state):
    state["in_tag"], state["tag_text"], state["quote"] = False, "", None
    m = re.match(r"<\s*(/?)\s*([a-zA-Z0-9-]+)", tag)
    if m and m.group(2).lower() in ("script", "style", "textarea", "pre", "code"):
        state["script"] = m.group(1) != "/"


def new_state():
    return {"in_tag": False, "tag_text": "", "quote": None, "script": False}


try:
    from jinja2.ext import Extension
    from jinja2.lexer import Token

    class AutoTranslate(Extension):
        """Every piece of words in a template's own HTML becomes {{ _auto_text("…") }} (see the top)."""

        def filter_stream(self, stream):
            state = new_state()
            for token in stream:
                if token.type != "data":
                    yield token
                    continue
                for kind, value in split_template_text(token.value, state):
                    if kind == "raw":
                        yield Token(token.lineno, "data", value)
                    else:
                        fn = "_auto_text" if kind == "text" else "_auto_attr"
                        yield Token(token.lineno, "variable_begin", "{{")
                        yield Token(token.lineno, "name", fn)
                        yield Token(token.lineno, "lparen", "(")
                        yield Token(token.lineno, "string", value)
                        yield Token(token.lineno, "rparen", ")")
                        yield Token(token.lineno, "variable_end", "}}")
except ImportError:  # pragma: no cover
    AutoTranslate = None


# ---- dates -----------------------------------------------------------------------------------------

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
}
SHORT_MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
}
DAYS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "fr": ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
}


def short_date(value, lang=None):
    """Nov 14, 2026 · 14 nov. 2026 · 14 Ugu. 2026 · 14 Nov 2026"""
    if not value:
        return ""
    lang = lang or current()
    mon = SHORT_MONTHS.get(lang, SHORT_MONTHS["en"])[value.month - 1]
    return f"{mon} {value.day}, {value.year}" if lang == "en" else f"{value.day} {mon} {value.year}"


def month_year(value, lang=None):
    """November 2026 · novembre 2026 · Ugushyingo 2026 · Novemba 2026"""
    if not value:
        return ""
    lang = lang or current()
    return f"{MONTHS.get(lang, MONTHS['en'])[value.month - 1]} {value.year}"


# ---- the app side ------------------------------------------------------------------------------------

def pick_language():
    """The language for this request: the device's choice (cookie), else English."""
    from flask import request

    lang = request.cookies.get(COOKIE)
    return lang if lang in LANGUAGES else DEFAULT


def init_app(app):
    from flask import Blueprint, g, redirect, request

    @app.before_request
    def _language():
        try:
            g.lang = pick_language()
        except Exception:  # noqa: BLE001 — never let the language stop a page
            g.lang = DEFAULT

    bp = Blueprint("i18n", __name__)

    @bp.route("/language", methods=["POST"])
    def set_language():
        """The switcher: remember the language on this device (a cookie), then go back to the page."""
        code = request.form.get("lang", "")
        from urllib.parse import urlparse

        from app.utils.security import safe_next_url

        back = request.form.get("next")
        if not back and request.referrer:                # the page it was pressed on, when it is on this site
            ref = urlparse(request.referrer)
            if ref.netloc == request.host:
                back = ref.path + ("?" + ref.query if ref.query else "")
        back = safe_next_url(back) or "/"
        response = redirect(back)
        if code in LANGUAGES:
            response.set_cookie(COOKIE, code, max_age=COOKIE_DAYS * 24 * 3600, samesite="Lax", secure=request.is_secure,
                                httponly=True)
        return response

    app.register_blueprint(bp)
    app.jinja_env.add_extension(AutoTranslate)
    app.jinja_env.globals.update(_=_, _m=_m, in_page_language=in_page_language, bold=bold, html=html, _auto_text=auto_text, _auto_attr=auto_attr, LANGUAGES=LANGUAGES,
                                 current_language=current)
    app.jinja_env.filters["tr_options"] = translate_options
    app.jinja_env.filters["month_year"] = month_year
    app.jinja_env.filters["month_short"] = lambda d: f"{SHORT_MONTHS.get(current(), SHORT_MONTHS['en'])[d.month - 1]} {d.year}" if d else ""
    app.jinja_env.filters["tr_pairs"] = lambda pairs: [(translate(a), b) for a, b in pairs]   # (category, amount) lists
    app.jinja_env.filters["tr_flashes"] = lambda messages: [(c, translate(m)) for c, m in messages]


_OPTION = re.compile(r"(<option\b[^>]*>)([^<]+)(</option>)")


def translate_options(html):
    """A rendered <select>: its options' words in the page's language (values stay as they are)."""
    if current() == DEFAULT or "<option" not in str(html):
        return html
    return Markup(_OPTION.sub(lambda m: m.group(1) + str(escape(translate(unescape(m.group(2))))) + m.group(3), str(html)))
