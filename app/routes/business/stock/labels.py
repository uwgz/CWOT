"""Location stickers (Stock → Locations → Print labels): names in capitals, as big as the sticker allows, placed from
the top-left margin (sizes in mm), with optional cut lines and a Code 128 barcode. stock/_labels_modal.html does the
same arithmetic to preview how many fit."""
from io import BytesIO

from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.pagesizes import A4, A5, LETTER
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

PAPERS = {"A4": A4, "Letter": LETTER, "A5": A5}
LIMITS = {"w": (10, 200), "h": (5, 100), "margin": (0, 30), "gap": (0, 20)}
DEFAULTS = {"w": 60, "h": 12, "margin": 10, "gap": 2, "paper": "A4"}
FONT = "Helvetica-Bold"


class LabelError(ValueError):
    pass


def clean(args):
    """The settings from the pop-up (a dict of strings), checked; LabelError says what is wrong."""
    out = {}
    for key, (low, high) in LIMITS.items():
        raw = (args.get(key) or str(DEFAULTS[key])).replace(",", ".").strip()
        try:
            value = float(raw)
        except ValueError:
            raise LabelError("Write the sizes in millimetres, with numbers only.") from None
        if not low <= value <= high:
            raise LabelError({"w": "The sticker's length must be between 10 and 200 mm.",
                              "h": "The sticker's height must be between 5 and 100 mm.",
                              "margin": "The margin must be between 0 and 30 mm.",
                              "gap": "The gap must be between 0 and 20 mm."}[key])
        out[key] = value
    out["paper"] = args.get("paper") if args.get("paper") in PAPERS else DEFAULTS["paper"]
    out["cut"] = args.get("cut") == "1"
    out["barcode"] = args.get("barcode") == "1"
    if grid(out)[0] < 1:
        raise LabelError("A sticker that big doesn't fit on the paper. Make it smaller or the margin smaller.")
    return out


def grid(s):
    """(columns, rows) of stickers on one page."""
    pw, ph = (v / mm for v in PAPERS[s["paper"]])
    cols = int((pw - 2 * s["margin"] + s["gap"]) // (s["w"] + s["gap"]))
    rows = int((ph - 2 * s["margin"] + s["gap"]) // (s["h"] + s["gap"]))
    return (cols, rows) if cols > 0 and rows > 0 else (0, 0)


def _fit(text, width, height):
    """The biggest font size (points) at which text fits in width × height."""
    size = height * 0.72
    while size > 4 and stringWidth(text, FONT, size) > width:
        size -= 0.25
    return max(size, 4)


def _barcode(c, text, x, y, width, height):
    try:
        probe = Code128(text, barWidth=1, barHeight=height, quiet=False)
    except Exception:  # noqa: BLE001 — a name Code 128 can't hold: the name alone
        return False
    bar = Code128(text, barWidth=min(width / probe.width, 1.2), barHeight=height, quiet=False)
    bar.drawOn(c, x + (width - bar.width) / 2, y)
    return True


def render(names, s, title="Location labels"):
    """The PDF: every name once, in capitals."""
    pw, ph = PAPERS[s["paper"]]
    cols, rows = grid(s)
    w, h, gap, margin = s["w"] * mm, s["h"] * mm, s["gap"] * mm, s["margin"] * mm
    pad = min(1.5 * mm, h * 0.12)
    out = BytesIO()
    c = canvas.Canvas(out, pagesize=(pw, ph))
    c.setTitle(title)
    per_page = cols * rows
    for i, name in enumerate(names):
        if i and i % per_page == 0:
            c.showPage()
        k = i % per_page
        x = margin + (k % cols) * (w + gap)
        y = ph - margin - (k // cols + 1) * h - (k // cols) * gap
        if s["cut"]:
            c.setStrokeColorRGB(0.72, 0.72, 0.72)
            c.setLineWidth(0.4)
            c.setDash(2, 2)
            c.rect(x, y, w, h)
            c.setDash()
        text = name.upper()
        inner_w = w - 2 * pad
        text_h = h - 2 * pad
        text_y = y + pad
        if s["barcode"] and h >= 9 * mm:
            bar_h = (h - 2 * pad) * 0.5
            if _barcode(c, text, x + pad, y + pad, inner_w, bar_h):
                text_h = h - 2 * pad - bar_h - pad * 0.6
                text_y = y + pad + bar_h + pad * 0.6
        size = _fit(text, inner_w, text_h)
        c.setFillColorRGB(0, 0, 0)
        c.setFont(FONT, size)
        c.drawCentredString(x + w / 2, text_y + (text_h - size * 0.72) / 2, text)
    if not names:
        c.setFont("Helvetica", 11)
        c.drawString(margin, ph - margin - 12, "No locations to print.")
    c.save()
    return out.getvalue()
