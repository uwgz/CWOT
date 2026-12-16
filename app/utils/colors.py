"""A business's colours (Settings): bar (top bar), primary (buttons, links, tabs), second (markers, counts, loading
line), third (chips, dashboard icons, brand line). Empty = CountWell One's. css_vars() derives tints, text shades and
black or white writing for light and dark mode."""
import re

DEFAULT_BAR = "#0a2a31"            # CountWell One's deep teal (the logo, the front page)
DEFAULTS = {"bar": DEFAULT_BAR, "primary": "#0f766e", "second": "#f5b229", "third": "#0d9488"}
SUGGESTED = ["#0a2a31", "#0f6cbd", "#14213d", "#1f5135", "#222831", "#7a1f2b", "#4b2e83", "#c2470a"]
SUGGESTED_EXTRA = ["#f26b1d", "#f59e0b", "#e03a3e", "#0d9488", "#16a34a", "#7c3aed", "#db2777"]
MIN_CONTRAST = 3.0          # white names, icons and button labels on it: at least 3 to 1
LIGHT_SURFACE, DARK_SURFACE = "#ffffff", "#26282c"


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def _luminance(hex_color):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in _rgb(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def contrast_with_white(hex_color):
    return contrast(hex_color, "#ffffff")


def mix(a, b, share_of_a):
    return _hex(tuple(x * share_of_a + y * (1 - share_of_a) for x, y in zip(_rgb(a), _rgb(b))))


def readable(color, background, minimum=4.5):
    """The colour, darkened or lightened just enough to read as text on the background."""
    towards = "#000000" if _luminance(background) > 0.4 else "#ffffff"
    for step in range(0, 101, 5):
        shade = mix(color, towards, 1 - step / 100)
        if contrast(shade, background) >= minimum:
            return shade
    return towards


def ink_on(color):
    """White or near-black writing, whichever reads better on the colour."""
    return "#ffffff" if contrast(color, "#ffffff") >= contrast(color, "#1f2328") else "#1f2328"


def clean_color(value, *, white_text=False):
    """'#1F5135' or '1f5135' -> '#1f5135'; raises ValueError with what to fix."""
    value = (value or "").strip().lower()
    if value and not value.startswith("#"):
        value = "#" + value                                   # "14213D" typed without the #
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        value = "#" + "".join(ch * 2 for ch in value[1:])
    if not re.fullmatch(r"#[0-9a-f]{6}", value):
        raise ValueError("Choose a colour from the picker, or type its code like #14213D.")
    if white_text and contrast_with_white(value) < MIN_CONTRAST:
        raise ValueError("That colour is too light: the white writing on it would be hard to read. Choose a darker one.")
    return value


def colors_of(business):
    return {"bar": getattr(business, "bar_color", None), "primary": getattr(business, "color_primary", None),
            "second": getattr(business, "color_second", None), "third": getattr(business, "color_third", None)}


def css_vars(business):
    """(light, dark) CSS declarations for the business's own colours, or None when it has none."""
    chosen = colors_of(business)
    if not any(chosen.values()):
        return None
    c = {k: v or DEFAULTS[k] for k, v in chosen.items()}
    light, dark = {}, {}
    if chosen["bar"]:
        light["bar"] = c["bar"]
        dark["bar"] = mix(c["bar"], "#000000", 0.8)
    if chosen["primary"]:
        p = c["primary"]
        light.update({"brand": p, "brand-soft": mix(p, LIGHT_SURFACE, 0.1)})
        dark.update({"brand": readable(p, DARK_SURFACE, 3.0), "brand-soft": mix(p, DARK_SURFACE, 0.25)})
    for key, name in (("second", "brand2"), ("third", "brand3")):
        col = c[key]
        light.update({name: col, f"{name}-soft": mix(col, LIGHT_SURFACE, 0.14), f"{name}-ink": ink_on(col),
                      f"{name}-text": readable(col, LIGHT_SURFACE)})
        dark.update({name: col, f"{name}-soft": mix(col, DARK_SURFACE, 0.22), f"{name}-ink": ink_on(col),
                     f"{name}-text": readable(col, DARK_SURFACE)})
    as_css = lambda d: " ".join(f"--c-{k}: {v};" for k, v in d.items())      # noqa: E731
    return as_css(light), as_css(dark)
