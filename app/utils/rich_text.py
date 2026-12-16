"""Safe rich text for journal entries: the editor's HTML is cleaned with a whitelist before it is stored and again
before it is shown (scripts, links, images, handlers and unknown styles are dropped)."""
import re
from html import escape, unescape
from html.parser import HTMLParser


DEFAULT_TEXT_COLOR = "#334155"  # slate-700, the normal text colour; picking it means "no colour"
MAX_HTML_LENGTH = 100_000

# Tag -> tag that is actually written out.
_TAGS = {
    "b": "b", "strong": "b",
    "i": "i", "em": "i",
    "u": "u",
    "ul": "ul", "ol": "ol", "li": "li",
    "br": "br",
    "p": "div", "div": "div",
    "span": "span",
}
# Tags whose whole content is thrown away, not just the tag.
_DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "template", "noscript", "textarea", "title", "svg"}

_RGB = re.compile(r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*([0-9.]+)\s*)?\)$")
_HEX = re.compile(r"^#(?:[0-9a-f]{3}|[0-9a-f]{6})$")


def _clean_color(value):
    value = (value or "").strip().lower()
    if _HEX.match(value):
        return value
    m = _RGB.match(value)
    if not m:
        return None
    r, g, b = (min(int(m.group(i)), 255) for i in (1, 2, 3))
    if m.group(4) is not None:
        try:
            if float(m.group(4)) == 0:  # fully transparent = no colour
                return None
        except ValueError:
            return None
    return "#{:02x}{:02x}{:02x}".format(r, g, b)


def _clean_style(style):
    """Keep only colour, background colour, bold, italic and underline."""
    kept = []
    for decl in (style or "").split(";"):
        if ":" not in decl:
            continue
        prop, _, value = decl.partition(":")
        prop, value = prop.strip().lower(), value.strip().lower()
        if prop == "color":
            color = _clean_color(value)
            if color and color != DEFAULT_TEXT_COLOR:
                kept.append("color:" + color)
        elif prop in ("background-color", "background"):
            color = _clean_color(value)
            if color:
                kept.append("background-color:" + color)
        elif prop == "font-weight" and value in ("bold", "600", "700", "800", "900"):
            kept.append("font-weight:700")
        elif prop == "font-style" and value == "italic":
            kept.append("font-style:italic")
        elif prop in ("text-decoration", "text-decoration-line") and "underline" in value:
            kept.append("text-decoration:underline")
    return ";".join(kept)


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []  # (source tag, written tag or None)
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_WITH_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in _TAGS or len(self.stack) > 40:
            return
        name = _TAGS[tag]
        if name == "br":
            self.out.append("<br>")
            return
        written = name
        if name == "span":
            style = _clean_style(dict(attrs).get("style"))
            if style:
                self.out.append('<span style="%s">' % style)
            else:
                written = None  # a span with nothing to say is dropped, its text stays
        else:
            self.out.append("<%s>" % name)
        self.stack.append((tag, written))

    def handle_startendtag(self, tag, attrs):
        # <br/> is fine; any other self-closing tag opens and closes at once
        if tag == "br":
            self.handle_starttag(tag, attrs)
        elif tag in _TAGS:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in _DROP_WITH_CONTENT:
            self.skip = max(self.skip - 1, 0)
            return
        if self.skip or tag not in _TAGS or _TAGS[tag] == "br":
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                while len(self.stack) > i:
                    _, written = self.stack.pop()
                    if written:
                        self.out.append("</%s>" % written)
                return

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))

    def finish(self):
        self.close()
        while self.stack:
            _, written = self.stack.pop()
            if written:
                self.out.append("</%s>" % written)
        return "".join(self.out)


_EDGE = re.compile(r"^(?:<br>|<div><br></div>|\s)+|(?:<br>|<div><br></div>|\s)+$")


def sanitize_html(raw):
    """Return the whitelisted version of raw (empty lines at the very start and end are trimmed)."""
    parser = _Sanitizer()
    parser.feed(raw or "")
    return _EDGE.sub("", parser.finish())


def plain_text(clean_html):
    """The visible text of already-sanitized HTML (used for the 'is it empty' check and for search)."""
    text = re.sub(r"<[^>]+>", " ", clean_html or "")
    return re.sub(r"\s+", " ", unescape(text).replace("\xa0", " ")).strip()


def body_to_html(body):
    """A stored journal body as safe HTML."""
    return sanitize_html(body or "")


def body_to_text(body):
    """A stored journal body as plain text, for searching."""
    return plain_text(sanitize_html(body or ""))
