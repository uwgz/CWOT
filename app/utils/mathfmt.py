"""Formulas for the Notes in a small TeX-like notation, turned into HTML:

    x_{i}  x^{2}  \\frac{a}{b}  \\sum_{i=1}^{n}  \\bar{x}  \\text{words}  \\max \\min \\round  \\ge \\le \\times \\ne \\approx

Single letters are italic; longer words upright. Everything else is escaped."""
import re
from html import escape

from markupsafe import Markup

_FUNCS = {"max", "min", "round", "if", "when"}
_SYMBOLS = {"ge": "≥", "le": "≤", "times": "×", "cdot": "·", "ne": "≠", "approx": "≈"}
_SUBSUP = re.compile(r"<sub>((?:(?!</?sub>).)*?)</sub><sup>((?:(?!</?sup>).)*?)</sup>")
_LETTER = re.compile(r"(?<![A-Za-z])([A-Za-z])(?![A-Za-z])")


def _group(s, i):
    """The argument at s[i]: {…} (balanced) or one character. Returns (text, next index)."""
    if i < len(s) and s[i] == "{":
        depth, j = 1, i + 1
        while j < len(s) and depth:
            depth += {"{": 1, "}": -1}.get(s[j], 0)
            j += 1
        return s[i + 1:j - 1], j
    return (s[i], i + 1) if i < len(s) else ("", i)


def _plain_text(text):
    """Escape, then italicise lone letters (variables)."""
    return _LETTER.sub(r"<i>\1</i>", escape(text, quote=False))   # no &#x27; entities for the italics to break


def _render(s):
    out, buf, i = [], [], 0

    def flush():
        if buf:
            out.append(_plain_text("".join(buf)))
            buf.clear()

    while i < len(s):
        ch = s[i]
        if ch in "_^":
            flush()
            arg, i = _group(s, i + 1)
            tag = "sub" if ch == "_" else "sup"
            out.append(f"<{tag}>{_render(arg)}</{tag}>")
        elif ch == "\\":
            m = re.match(r"\\([a-z]+)", s[i:])
            if not m:                                   # \% \{ … : the character itself
                buf.append(s[i + 1:i + 2])
                i += 2
                continue
            name = m.group(1)
            i += len(name) + 1
            flush()
            if name == "frac":
                num, i = _group(s, i)
                den, i = _group(s, i)
                out.append(f'<span class="mfrac"><span>{_render(num)}</span><span>{_render(den)}</span></span>')
            elif name == "sum":
                lo = hi = ""
                while i < len(s) and s[i] in "_^":
                    arg, j = _group(s, i + 1)
                    lo, hi = (arg, hi) if s[i] == "_" else (lo, arg)
                    i = j
                out.append(f'<span class="msum"><span>{_render(hi)}</span><span class="msig">Σ</span>'
                           f'<span>{_render(lo)}</span></span>')
            elif name == "bar":
                arg, i = _group(s, i)
                out.append(f'<span class="mbar">{_render(arg)}</span>')
            elif name == "text":
                arg, i = _group(s, i)
                out.append(f'<span class="mtext">{escape(arg)}</span>')
            elif name in _SYMBOLS:
                out.append(_SYMBOLS[name])
            elif name in _FUNCS:
                out.append(f'<span class="mtext">{name}</span>')
            else:
                buf.append("\\" + name)
        else:
            buf.append(ch)
            i += 1
    flush()
    html = "".join(out)
    # x_{i}^{sold}: the two stacked over each other, like a textbook, instead of one after the other
    return _SUBSUP.sub(r'<span class="mss"><span>\2</span><span>\1</span></span>', html)


def math(src):
    """One formula as HTML."""
    return Markup(f'<span class="math">{_render(str(src or ""))}</span>')


def plain(src):
    """The same formula as plain words, for search: '\\frac{a}{b}' -> 'a b'."""
    text = re.sub(r"\\(frac|sum|bar|text|max|min|round|ge|le|times|cdot|ne|approx)", " ", str(src or ""))
    return re.sub(r"\s+", " ", re.sub(r"[{}_^\\]", " ", text)).strip()


def register(app):
    app.jinja_env.filters["math"] = math
    app.jinja_env.filters["math_plain"] = plain
