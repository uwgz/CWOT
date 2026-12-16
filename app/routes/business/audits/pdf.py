"""Audit PDFs: count_sheet() (a blank count sheet) and closing() (signature, name, date and seal)."""
import os
from datetime import datetime
from io import BytesIO
from math import cos, pi, sin

from app.routes.business.reports.data import Column, Report, Section, row

B = "\u00a0\n\u00a0"         # an empty box tall enough to write in by hand


def count_sheet(audit):
    from app.routes.business.reports import pdf

    exp = audit.expected or {}
    sections = []
    if audit.has("stock"):
        cols = [Column("Product"), Column("SKU"), Column("Location"), Column("Unit")]
        if not audit.blind:
            cols.append(Column("Books", "int"))
        cols += [Column("Counted"), Column("Damaged"), Column("Note")]
        rows = []
        for x in exp.get("stock", []):
            cells = [x["name"], x["sku"], x["location"], x["unit"]]
            if not audit.blind:
                cells.append(x["quantity"])
            rows.append(row(*cells, B, B, B))
        rows += [row(*([B] * len(cols))) for _ in range(6)]                   # products found that are not listed
        sections.append(Section("Stock count", cols, rows,
                                note="Count what you see, one line per product and place. Empty lines at the end: products you found that are not on the list."))
    if audit.has("cash"):
        sections.append(Section("Cash count", [Column("Where (till, safe, mobile money, bank)"), Column("Amount")],
                                [row(B, B) for _ in range(6)]))
    if audit.has("documents"):
        sections.append(Section("Receipts and invoices", [Column("Date"), Column("No."), Column("Who / what"),
                                                          Column("Amount", "money"), Column("Seen / missing / wrong"), Column("Note")],
                                [row(x["date"], x["no"], x["party"], x["amount"], B, B) for x in exp.get("documents", [])]))
    if audit.has("assets"):
        sections.append(Section("Items for rent", [Column("Item"), Column("Counted"), Column("Good / worn / broken"), Column("Note")],
                                [row(x["name"], B, B, B) for x in exp.get("assets", [])]))
    if audit.has("checklist"):
        sections.append(Section("How things are run", [Column("Question"), Column("Yes / no / n.a."), Column("Note")],
                                [row(x["text"], B, B) for x in exp.get("checklist", [])]))
    rep = Report(key="audit-sheet", title=f"Count sheet — {audit.title}", period="Auditor: ______________________",
                 start=None, end=None, sections=sections, business=audit.business, user=None, generated_at=datetime.now())
    rep.closing = _sign_here
    return pdf.render(rep)


def _sign_here(width):
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer

    from app.routes.business.reports.pdf import FONT
    style = ParagraphStyle("sign", fontName=FONT, fontSize=10, leading=22)
    return [Spacer(1, 8 * mm),
            Paragraph("Name: ________________________________ &nbsp;&nbsp; Date: ______________ &nbsp;&nbsp; "
                      "Signature: ________________________", style)]


def closing(audit):
    """The signature block at the end of the audit report."""
    def build(width):
        from reportlab.lib import colors
        from reportlab.lib.units import mm
        from reportlab.lib.utils import ImageReader
        from reportlab.platypus import CondPageBreak, Flowable

        from app.routes.business.reports.pdf import _ASSETS, BOLD, BRAND, FONT, INK, MUTED

        logo = ImageReader(os.path.join(_ASSETS, "email-logo.png"))
        sig = ImageReader(BytesIO(audit.signature)) if audit.signature else None
        when = audit.submitted_at.strftime("%d %B %Y, %H:%M") if audit.submitted_at else "Not sent yet"

        class Block(Flowable):
            def __init__(self):
                super().__init__()
                self.width, self.height = width, 42 * mm

            def draw(self):
                c = self.canv
                # the auditor's signature over a line
                x0, base = 0, 15 * mm
                if sig:
                    w, h = sig.getSize()
                    scale = min(70 * mm / w, 20 * mm / h)
                    c.drawImage(sig, x0, base + 1 * mm, w * scale, h * scale, mask="auto")
                c.setStrokeColor(INK)
                c.setLineWidth(0.7)
                c.line(x0, base, x0 + 80 * mm, base)
                c.setFillColor(INK)
                c.setFont(BOLD, 9.5)
                c.drawString(x0, base - 5 * mm, audit.auditor_name or "Auditor")
                c.setFont(FONT, 8)
                c.setFillColor(MUTED)
                if audit.auditor_detail:
                    c.drawString(x0, base - 9 * mm, audit.auditor_detail)
                c.drawString(x0, base - (13 if audit.auditor_detail else 9) * mm, f"Signed {when}")
                # CountWell One's seal, on the right
                R = 16 * mm
                cx, cy = width - R - 2 * mm, self.height / 2
                c.setStrokeColor(BRAND)
                c.setLineWidth(1.5)
                c.circle(cx, cy, R)
                c.setLineWidth(0.6)
                c.circle(cx, cy, R - 2.1 * mm)
                c.circle(cx, cy, R - 7.2 * mm)
                text = "COUNTWELL ONE · BUSINESS AUDIT · "
                c.setFillColor(BRAND)
                c.setFont(BOLD, 6.2)
                radius = R - 5.5 * mm
                for i, ch in enumerate(text):
                    a = pi / 2 - 2 * pi * i / len(text)
                    c.saveState()
                    c.translate(cx + radius * cos(a), cy + radius * sin(a))
                    c.rotate(a * 180 / pi - 90)
                    c.drawCentredString(0, 0, ch)
                    c.restoreState()
                s = 2 * (R - 8.2 * mm)
                c.drawImage(logo, cx - s / 2, cy - s / 2, s, s, mask="auto")
                c.setFillColor(MUTED)
                c.setFont(FONT, 7)
                c.drawRightString(cx - R - 4 * mm, cy - 1 * mm, f"Audit “{audit.title}”")
                c.drawRightString(cx - R - 4 * mm, cy - 4.5 * mm, f"Made by {audit.created_by_name or audit.business.name}")
                c.setFillColor(colors.HexColor("#1f2328"))

        return [CondPageBreak(48 * mm), Block()]
    return build
