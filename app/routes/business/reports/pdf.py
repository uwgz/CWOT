"""A report as an A4 PDF (reportlab): business and report headers, "Page x of y"; DejaVu Sans for accents and
symbols."""
import os
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.utils import money
from config import BASE_DIR

_ASSETS = os.path.join(BASE_DIR, "app", "assets")          # fonts and the CountWell One logo (from the project root)
FONT, BOLD = "CountwellSans", "CountwellSans-Bold"
BRAND = colors.HexColor("#0f766e")
INK, MUTED, LINE, SOFT = colors.HexColor("#1f2328"), colors.HexColor("#5f6670"), colors.HexColor("#d9dce0"), colors.HexColor("#f3f6fa")
GOOD, BAD = colors.HexColor("#0e7a55"), colors.HexColor("#c0261b")


def _fonts():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(FONT, os.path.join(_ASSETS, "fonts", "DejaVuSansCondensed.ttf")))
        pdfmetrics.registerFont(TTFont(BOLD, os.path.join(_ASSETS, "fonts", "DejaVuSansCondensed-Bold.ttf")))


def cell_text(value, kind, currency):
    """What a cell shows: amounts in the business currency (12,500 or 12.50), percentages with one decimal."""
    if value is None or value == "":
        return ""
    if isinstance(value, str):                  # a label in a number column ("Total", "30 sales")
        return value
    if kind == "money":
        n = money.to_major(value, currency)
        d = money.decimals(currency)
        text = f"{abs(n):,.{d}f}"
        return f"−{text}" if value < 0 else text
    if kind == "pct":
        return f"{value:,.1f}%"
    if kind == "int":
        return f"{value:,}"
    if kind == "date":
        return value.strftime("%d %b %Y")
    return str(value)


def contact_lines(business):
    info = business.info if hasattr(business, "info") else (lambda f: getattr(business, f, None))   # a branch: else main's
    parts = [info("contact_phone"), info("contact_email")]
    lines = [" · ".join(p for p in parts if p)] if any(parts) else []
    if info("contact_address"):
        lines.append(info("contact_address"))
    if info("tax_id"):
        lines.append(f"TIN {info('tax_id')}")
    return lines


def logo_bytes(business):
    """The business's own logo, else CountWell One's."""
    business = getattr(business, "company", business)        # a branch: its company's logo
    if getattr(business, "logo_version", None) and business.logo:
        return business.logo
    with open(os.path.join(_ASSETS, "email-logo.png"), "rb") as f:
        return f.read()


class _NumberedCanvas(pdfcanvas.Canvas):
    """Draws "Page x of y": pages are kept until the total is known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont(FONT, 7.5)
            self.setFillColor(MUTED)
            self.drawRightString(self._pagesize[0] - 14 * mm, 9 * mm, f"Page {self._pageNumber} of {total}")
            self.drawString(14 * mm, 9 * mm, "Made with CountWell One · amounts in " + self._cw_currency)
            super().showPage()
        super().save()


def render(report):
    _fonts()
    business, currency = report.business, report.business.currency
    wide = any(len(s.columns) > 6 for s in report.sections)
    pagesize = landscape(A4) if wide else A4
    width, height = pagesize
    margin = 14 * mm
    header_h = 30 * mm
    logo = ImageReader(BytesIO(logo_bytes(business)))
    lw, lh = logo.getSize()
    contact = contact_lines(business)
    when = report.generated_at.strftime("%d %b %Y, %H:%M")
    by = f"{report.user.full_name} (@{report.user.username})" if report.user else ""

    def header(c, doc):
        c.saveState()
        top = height - margin
        box = 18 * mm
        scale = min(box / lw, box / lh)
        c.drawImage(logo, margin, top - lh * scale, lw * scale, lh * scale, mask="auto")
        x = margin + lw * scale + 4 * mm
        c.setFillColor(INK)
        c.setFont(BOLD, 13)
        c.drawString(x, top - 5 * mm, business.name)
        c.setFont(FONT, 8.5)
        c.setFillColor(MUTED)
        c.drawString(x, top - 9.5 * mm, f"@{business.username}")
        for i, line in enumerate(contact[:3]):
            c.drawString(x, top - (13.5 + i * 3.8) * mm, line)
        c.setFillColor(BRAND)
        c.setFont(BOLD, 13)
        c.drawRightString(width - margin, top - 5 * mm, report.title)
        c.setFillColor(INK)
        c.setFont(FONT, 9)
        c.drawRightString(width - margin, top - 10 * mm, report.period)
        c.setFillColor(MUTED)
        c.setFont(FONT, 7.5)
        c.drawRightString(width - margin, top - 14 * mm, f"Made {when}")
        if by:
            c.drawRightString(width - margin, top - 17.8 * mm, f"by {by}")
        c.setStrokeColor(BRAND)
        c.setLineWidth(1.2)
        c.line(margin, top - header_h + 4 * mm, width - margin, top - header_h + 4 * mm)
        c.restoreState()

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=pagesize, leftMargin=margin, rightMargin=margin,
                            topMargin=margin + header_h, bottomMargin=16 * mm,
                            title=f"{business.name} — {report.title} — {report.period}", author=by or business.name,
                            creator="CountWell One")
    h2 = ParagraphStyle("h2", fontName=BOLD, fontSize=11.5, textColor=INK, spaceBefore=4, spaceAfter=5)
    note = ParagraphStyle("note", fontName=FONT, fontSize=7.5, textColor=MUTED, leading=10, spaceBefore=4)
    body = ParagraphStyle("cell", fontName=FONT, fontSize=8.2, leading=10, textColor=INK)
    body_r = ParagraphStyle("cellr", parent=body, alignment=TA_RIGHT)
    bold = ParagraphStyle("cellb", parent=body, fontName=BOLD)
    bold_r = ParagraphStyle("cellbr", parent=bold, alignment=TA_RIGHT)

    story = []
    usable = width - 2 * margin
    for section in report.sections:
        numeric = [c.kind in ("money", "int", "pct") for c in section.columns]
        head = [Paragraph(f'<font color="white"><b>{_esc(c.label)}</b></font>', body_r if numeric[i] else body)
                for i, c in enumerate(section.columns)]
        data, styles = [head], []
        for r_index, r in enumerate(section.rows, start=1):
            cells, style = (r["cells"], r["style"]) if isinstance(r, dict) else (r, None)
            strong = style in ("total", "head", "sub")
            line = []
            for i, (value, col) in enumerate(zip(cells, section.columns)):
                raw = cell_text(value, col.kind, currency)
                indent = len(raw) - len(raw.lstrip(" "))          # "   Rent & utilities": a line under a heading
                text = "&nbsp;" * (indent * 2) + _esc(raw.lstrip(" "))
                ps = (bold_r if numeric[i] else bold) if strong else (body_r if numeric[i] else body)
                if col.kind == "money" and isinstance(value, int) and value < 0 and not strong:
                    text = f'<font color="{BAD.hexval()}">{text}</font>'
                line.append(Paragraph(text, ps))
            data.append(line)
            if style == "total":
                styles += [("LINEABOVE", (0, r_index), (-1, r_index), 0.8, INK), ("BACKGROUND", (0, r_index), (-1, r_index), SOFT)]
            elif style == "head":
                styles += [("TOPPADDING", (0, r_index), (-1, r_index), 7)]
            elif style == "sub":
                styles += [("LINEABOVE", (0, r_index), (-1, r_index), 0.4, LINE)]
        if len(data) == 1:
            data.append([Paragraph("Nothing in this period.", note)] + [""] * (len(section.columns) - 1))
            styles.append(("SPAN", (0, 1), (-1, 1)))
        first = 0.34 if len(section.columns) <= 3 else (0.22 if len(section.columns) <= 6 else 0.16)
        rest = (1 - first) / max(1, len(section.columns) - 1)
        widths = [usable * first] + [usable * rest] * (len(section.columns) - 1)
        if len(section.columns) == 2:
            widths = [usable * 0.7, usable * 0.3]
        elif len(section.columns) == 1:
            widths = [usable]
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), BRAND), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ] + styles))
        block = [Paragraph(_esc(section.title), h2), table]
        if section.note:
            block.append(Paragraph(_esc(section.note), note))
        if len(data) <= 14:
            story.append(KeepTogether(block))           # a short table stays with its title
        else:
            story.extend(block)                          # a long one may break across pages (its header repeats)
        story.append(Spacer(1, 7 * mm))

    if getattr(report, "closing", None):
        story += report.closing(usable)

    def make_canvas(*args, **kwargs):
        c = _NumberedCanvas(*args, **kwargs)
        c._cw_currency = f"{currency} ({money.decimals(currency) and 'with cents' or 'whole units'})"
        return c

    doc.build(story, onFirstPage=header, onLaterPages=header, canvasmaker=make_canvas)
    return out.getvalue()


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
