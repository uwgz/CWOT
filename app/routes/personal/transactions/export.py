"""Transactions → Download as PDF (A4 landscape: header, totals per currency, the ledger, seal and document number)
or Excel (real dates and numbers, filters, a Summary sheet). Amounts stay in their account's currency."""
import hashlib
import os
from collections import OrderedDict
from datetime import date, datetime, timedelta
from io import BytesIO
from math import cos, pi, sin

from app.routes.personal.transactions import services
from app.utils.timezones import personal_today

TYPES = OrderedDict([("all", "All"), ("expense", "Expense"), ("income", "Income"), ("transfer", "Transfer"), ("loan", "Loan")])
PERIODS = OrderedDict([("all", "All time"), ("this_month", "This month"), ("last_month", "Last month"),
                       ("this_year", "This year"), ("last_12", "Last 12 months"), ("custom", "Choose dates")])
NO_CENTS = {"RWF", "UGX", "BIF", "JPY", "KRW", "XAF", "XOF", "CLP", "VND", "PYG", "ISK"}


class ExportError(ValueError):
    pass


def kind_of(r):
    """The same four kinds as the filter buttons on the page."""
    if r.get("transfer_id"):
        return "transfer"
    if r.get("type") == "loan":
        return "loan"
    return "income" if r["amount"] > 0 else "expense"


def period_range(period, start=None, end=None, today=None):
    """(first day, last day, words) for a period key; None for an open end."""
    today = today or personal_today()
    if period == "this_month":
        return today.replace(day=1), today, today.strftime("%B %Y")
    if period == "last_month":
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last, last.strftime("%B %Y")
    if period == "this_year":
        return today.replace(month=1, day=1), today, str(today.year)
    if period == "last_12":
        first = (today.replace(day=1) - timedelta(days=330)).replace(day=1)
        return first, today, f"{first.strftime('%b %Y')} – {today.strftime('%b %Y')}"
    if period == "custom":
        try:
            a, b = date.fromisoformat(start or ""), date.fromisoformat(end or "")
        except ValueError:
            raise ExportError("Choose the first and the last day.")
        if a > b:
            a, b = b, a
        if (b - a).days > 366 * 20:
            raise ExportError("Choose a shorter period.")
        return a, b, f"{a.strftime('%d %b %Y')} – {b.strftime('%d %b %Y')}"
    return None, None, "All time"


def collect(user, kind="all", period="all", start=None, end=None):
    """The rows for the file, oldest first, with the words that describe the choice."""
    if kind not in TYPES:
        kind = "all"
    if period not in PERIODS:
        period = "all"
    first, last, words = period_range(period, start, end)
    rows = []
    for r in services.all_tx(user):
        d = date.fromisoformat(r["date"][:10])
        if (first and d < first) or (last and d > last):
            continue
        k = kind_of(r)
        if kind != "all" and k != kind:
            continue
        to = r.get("to") or {}
        rows.append({
            "date": d, "kind": k, "description": r.get("note") or r.get("category") or ("Transfer" if k == "transfer" else "Transaction"),
            "account": f"{r['account']} → {to.get('account', '')}" if k == "transfer" else r["account"],
            "category": (r.get("category") or "Internal Account Transfer") if k == "transfer"
                        else (r.get("category") or (f"Loan · {r['loan']}" if r.get("loan") else "")),
            "currency": r["currency"], "amount": abs(r["amount"]) if k == "transfer" else r["amount"],
            "balance": r["balance"], "received": to.get("amount") if k == "transfer" else None,
            "received_currency": to.get("currency") if k == "transfer" else None,
            "upcoming": bool(r.get("scheduled")),
        })
    rows.reverse()
    return rows, {"type": TYPES[kind], "period": words}


def summary(rows):
    """Per currency: money in, money out (income and expenses; loans by their sign) and transfers."""
    out = OrderedDict()
    for r in rows:
        s = out.setdefault(r["currency"], {"in": 0.0, "out": 0.0, "moved": 0.0, "count": 0})
        s["count"] += 1
        if r["kind"] == "transfer":
            s["moved"] += r["amount"]
        elif r["amount"] > 0:
            s["in"] += r["amount"]
        else:
            s["out"] += -r["amount"]
    return out


def amount_text(value, currency, sign=False):
    if value is None:
        return ""
    d = 0 if currency in NO_CENTS else 2
    text = f"{abs(value):,.{d}f}"
    if value < 0:
        return "−" + text
    return ("+" + text) if sign and value > 0 else text


def document_number(user, made):
    digest = hashlib.sha256(f"{user.id}:{made.isoformat()}".encode()).hexdigest()[:8].upper()
    return f"CW-P-{made:%Y%m%d}-{digest}"


# ------------------------------------------------------------------------------------------------------------- PDF
def _photo(user, size=240):
    """The profile photo as a round PNG, or None."""
    from PIL import Image, ImageDraw, ImageOps

    photo = getattr(user, "photo", None)
    if photo is None:
        return None
    try:
        im = Image.open(BytesIO(photo.data))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = ImageOps.fit(im, (size, size), Image.LANCZOS)
    except Exception:                                    # a photo that can't be read: initials instead
        return None
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    im.putalpha(mask)
    out = BytesIO()
    im.save(out, "PNG")
    out.seek(0)
    return out


def _initials(name):
    parts = [p for p in (name or "").split() if p]
    return ((parts[0][0] if parts else "?") + (parts[-1][0] if len(parts) > 1 else "")).upper()


def pdf(user, rows, chosen, made=None):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)

    from app.routes.business.reports.pdf import BOLD, FONT, _ASSETS, _NumberedCanvas, _esc, _fonts

    _fonts()
    made = made or datetime.now()
    number = document_number(user, made)
    BLUE, TEAL = colors.HexColor("#1d4ed8"), colors.HexColor("#0f8a7e")
    INK, MUTED, LINE, SOFT = colors.HexColor("#0f172a"), colors.HexColor("#64748b"), colors.HexColor("#e2e8f0"), colors.HexColor("#f1f5f9")
    GOOD, BAD = colors.HexColor("#047857"), colors.HexColor("#b91c1c")
    TONE = {"income": GOOD, "expense": BAD, "transfer": BLUE, "loan": colors.HexColor("#b45309")}
    pagesize = landscape(A4)
    width, height = pagesize
    margin, header_h = 14 * mm, 27 * mm
    logo = ImageReader(os.path.join(_ASSETS, "email-logo.png"))
    face = _photo(user)
    face = ImageReader(face) if face else None
    username = f"@{user.username}" if getattr(user, "username", None) else ""

    def header(c, doc):
        c.saveState()
        top = height - margin
        c.drawImage(logo, margin, top - 14 * mm, 14 * mm, 14 * mm, mask="auto")
        c.setFillColor(INK)
        c.setFont(BOLD, 14)
        c.drawString(margin + 17 * mm, top - 6 * mm, "CountWellOne")
        c.setFont(FONT, 8.5)
        c.setFillColor(MUTED)
        c.drawString(margin + 17 * mm, top - 10.5 * mm, "Personal · your personal accountant")
        # the person, on the right: photo, name, email, @username
        r = 7.5 * mm
        cx, cy = width - margin - r, top - 7 * mm
        if face:
            c.drawImage(face, cx - r, cy - r, 2 * r, 2 * r, mask="auto")
        else:
            c.setFillColor(BLUE)
            c.circle(cx, cy, r, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFont(BOLD, 11)
            c.drawCentredString(cx, cy - 3.8, _initials(user.name))
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.circle(cx, cy, r, stroke=1, fill=0)
        x = cx - r - 3 * mm
        c.setFillColor(INK)
        c.setFont(BOLD, 11)
        c.drawRightString(x, top - 5 * mm, user.name)
        c.setFont(FONT, 8.5)
        c.setFillColor(MUTED)
        c.drawRightString(x, top - 9.3 * mm, user.email)
        if username:
            c.drawRightString(x, top - 13.2 * mm, username)
        # a thin band in the app's colours
        y = top - header_h + 7 * mm
        steps = 60
        for i in range(steps):
            t = i / (steps - 1)
            c.setFillColor(colors.Color(BLUE.red + (TEAL.red - BLUE.red) * t, BLUE.green + (TEAL.green - BLUE.green) * t,
                                        BLUE.blue + (TEAL.blue - BLUE.blue) * t))
            w = (width - 2 * margin) / steps
            c.rect(margin + i * w, y, w + 0.3, 1.1 * mm, stroke=0, fill=1)
        c.restoreState()

    title = ParagraphStyle("t", fontName=BOLD, fontSize=19, textColor=INK, leading=23)
    sub = ParagraphStyle("s", fontName=FONT, fontSize=9.5, textColor=MUTED, leading=13)
    h2 = ParagraphStyle("h2", fontName=BOLD, fontSize=11.5, textColor=INK, spaceBefore=2, spaceAfter=5)
    body = ParagraphStyle("b", fontName=FONT, fontSize=8.3, leading=10.4, textColor=INK)
    body_r = ParagraphStyle("br", parent=body, alignment=TA_RIGHT)
    small = ParagraphStyle("sm", parent=body, fontSize=7.2, textColor=MUTED, leading=9)
    head = ParagraphStyle("h", parent=body, fontName=BOLD, textColor=colors.white)
    head_r = ParagraphStyle("hr", parent=head, alignment=TA_RIGHT)

    story = [Paragraph("Transactions", title),
             Paragraph(_esc(f"{chosen['period']} · {chosen['type']} · {len(rows)} transaction{'s' if len(rows) != 1 else ''} · "
                            f"made {made:%d %b %Y, %H:%M}"), sub),
             Spacer(1, 6 * mm)]

    # money in and out, per currency
    sums = summary(rows)
    if sums:
        data = [[Paragraph(x, head if i == 0 else head_r) for i, x in
                 enumerate(["Currency", "Money in", "Money out", "Net", "Moved between accounts", "Transactions"])]]
        for cur, s in sums.items():
            net = s["in"] - s["out"]
            data.append([Paragraph(f"<b>{cur}</b>", body),
                         Paragraph(f'<font color="{GOOD.hexval()}">{amount_text(s["in"], cur)}</font>', body_r),
                         Paragraph(f'<font color="{BAD.hexval()}">{amount_text(s["out"], cur)}</font>', body_r),
                         Paragraph(f'<b><font color="{(GOOD if net >= 0 else BAD).hexval()}">{amount_text(net, cur, sign=True)}</font></b>', body_r),
                         Paragraph(amount_text(s["moved"], cur), body_r), Paragraph(f"{s['count']:,}", body_r)])
        t = Table(data, colWidths=[38 * mm, 45 * mm, 45 * mm, 45 * mm, 50 * mm, 32 * mm], hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INK), ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT])]))
        story += [KeepTogether([Paragraph("Summary", h2), t]),
                  Paragraph("Each currency on its own line: nothing is converted. A transfer moves money between your own "
                            "accounts, so it is neither money in nor money out.", small), Spacer(1, 7 * mm)]

    # the transactions
    cols = ["#", "Date", "Description", "Type", "Account", "Category", "Amount", "Balance after"]
    widths = [9 * mm, 22 * mm, 62 * mm, 20 * mm, 50 * mm, 38 * mm, 34 * mm, 34 * mm]
    data = [[Paragraph(x, head_r if i >= 6 else head) for i, x in enumerate(cols)]]
    styles = []
    for i, r in enumerate(rows, 1):
        cur = r["currency"]
        tone = TONE[r["kind"]]
        amount = amount_text(r["amount"], cur, sign=r["kind"] != "transfer") + f" {cur}"
        if r["received"] is not None and r["received_currency"] and r["received_currency"] != cur:
            amount += f'<br/><font size="6.8" color="{MUTED.hexval()}">received {amount_text(r["received"], r["received_currency"])} {r["received_currency"]}</font>'
        desc = _esc(r["description"]) + (f' <font size="6.8" color="{colors.HexColor("#b45309").hexval()}">upcoming</font>' if r["upcoming"] else "")
        data.append([Paragraph(str(i), small), Paragraph(r["date"].strftime("%d %b %Y"), body), Paragraph(desc, body),
                     Paragraph(f'<font color="{tone.hexval()}">{r["kind"].title()}</font>', body),
                     Paragraph(_esc(r["account"]), body), Paragraph(_esc(r["category"]), body),
                     Paragraph(f'<font color="{tone.hexval()}">{amount}</font>', body_r),
                     Paragraph(amount_text(r["balance"], cur) + f" {cur}", body_r)])
    if len(data) == 1:
        data.append([Paragraph("No transactions for this choice.", small)] + [""] * 7)
        styles.append(("SPAN", (0, 1), (-1, 1)))
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BLUE), ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3.4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT])] + styles))
    story += [Paragraph("Details", h2), t, Spacer(1, 10 * mm)]

    class Seal(Flowable):
        """CountWellOne's round seal with the logo, and the signature line."""
        def __init__(self):
            super().__init__()
            self.width, self.height = width - 2 * margin, 40 * mm

        def draw(self):
            c = self.canv
            R = 17 * mm
            cx, cy = R + 2 * mm, self.height / 2
            c.setStrokeColor(BLUE)
            c.setLineWidth(1.6)
            c.circle(cx, cy, R)
            c.setLineWidth(0.6)
            c.circle(cx, cy, R - 2.2 * mm)
            c.circle(cx, cy, R - 7.6 * mm)
            text = "COUNTWELLONE · PERSONAL ACCOUNTANT · "
            c.setFillColor(BLUE)
            c.setFont(BOLD, 6.4)
            radius = R - 5.8 * mm
            for i, ch in enumerate(text):
                a = pi / 2 - 2 * pi * i / len(text)
                c.saveState()
                c.translate(cx + radius * cos(a), cy + radius * sin(a))
                c.rotate(a * 180 / pi - 90)
                c.drawCentredString(0, 0, ch)
                c.restoreState()
            s = 2 * (R - 8.6 * mm)
            c.drawImage(logo, cx - s / 2, cy - s / 2, s, s, mask="auto")
            # the signature line
            x = cx + R + 10 * mm
            c.setFillColor(BLUE)
            c.setFont(BOLD, 17)
            c.drawString(x, cy + 6 * mm, "CountWellOne")
            c.setStrokeColor(INK)
            c.setLineWidth(0.7)
            c.line(x, cy + 3.5 * mm, x + 85 * mm, cy + 3.5 * mm)
            c.setFillColor(INK)
            c.setFont(BOLD, 8.5)
            c.drawString(x, cy - 0.5 * mm, f"Exported for {user.name}")
            c.setFillColor(MUTED)
            c.setFont(FONT, 7.8)
            c.drawString(x, cy - 4.6 * mm, f"{user.email} · {made:%d %B %Y, %H:%M}")
            c.drawString(x, cy - 8.4 * mm, f"Document {number}")
            c.drawString(x, cy - 12.2 * mm, "A copy of the records kept in CountWellOne on that day.")

    story += [CondPageBreak(45 * mm), Seal()]

    def make_canvas(*args, **kwargs):
        canvas = _NumberedCanvas(*args, **kwargs)
        canvas._cw_currency = "each account's own currency"
        return canvas

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=pagesize, leftMargin=margin - 6, rightMargin=margin - 6, topMargin=margin + header_h,
                            bottomMargin=16 * mm, title=f"Transactions — {user.name} — {chosen['period']}",
                            author=user.name, creator="CountWellOne", subject=number)
    doc.build(story, onFirstPage=header, onLaterPages=header, canvasmaker=make_canvas)
    return out.getvalue()


# ----------------------------------------------------------------------------------------------------------- Excel
def xlsx(user, rows, chosen, made=None):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from app.routes.business.reports.pdf import _ASSETS

    made = made or datetime.now()
    blue, ink, muted = "1D4ED8", "0F172A", "64748B"
    head_fill, soft = PatternFill("solid", fgColor=blue), PatternFill("solid", fgColor="F1F5F9")
    hair = Border(bottom=Side(style="hair", color="CBD5E1"))
    tone = {"income": "047857", "expense": "B91C1C", "transfer": blue, "loan": "B45309"}

    def number_format(cur):
        return '#,##0;[Red]-#,##0' if cur in NO_CENTS else '#,##0.00;[Red]-#,##0.00'

    wb = Workbook()
    ws = wb.active
    ws.title = "Transactions"
    try:
        img = XLImage(os.path.join(_ASSETS, "email-logo.png"))
        img.width = img.height = 44
        ws.add_image(img, "A1")
    except Exception:                                      # Pillow missing: the file works without the logo
        pass
    ws["C1"] = "CountWellOne · Transactions"
    ws["C1"].font = Font(bold=True, size=15, color=ink)
    ws["C2"] = f"{user.name} · {user.email}" + (f" · @{user.username}" if getattr(user, "username", None) else "")
    ws["C2"].font = Font(size=10, color=muted)
    ws["C3"] = f"{chosen['period']} · {chosen['type']} · {len(rows)} transactions · made {made:%d %b %Y, %H:%M} · {document_number(user, made)}"
    ws["C3"].font = Font(size=9, color=muted)
    ws.row_dimensions[1].height = 22

    cols = [("#", 6), ("Date", 13), ("Description", 38), ("Type", 11), ("Account", 30), ("Category", 24),
            ("Amount", 15), ("Currency", 10), ("Balance after", 16), ("Received", 15), ("Received in", 12)]
    top = 5
    for i, (label, w) in enumerate(cols, 1):
        cell = ws.cell(row=top, column=i, value=label)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
        cell.alignment = Alignment(horizontal="right" if label in ("Amount", "Balance after", "Received") else "left", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[top].height = 20
    for n, r in enumerate(rows, 1):
        row = top + n
        cur = r["currency"]
        values = [n, r["date"], r["description"] + (" (upcoming)" if r["upcoming"] else ""), r["kind"].title(), r["account"],
                  r["category"], r["amount"], cur, r["balance"], r["received"], r["received_currency"]]
        for i, v in enumerate(values, 1):
            cell = ws.cell(row=row, column=i, value=v)
            if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
                cell.data_type = "s"               # a note such as "=1+1" stays text, never a formula
            cell.border = hair
            if n % 2 == 0:
                cell.fill = soft
        ws.cell(row=row, column=2).number_format = "DD MMM YYYY"
        ws.cell(row=row, column=4).font = Font(color=tone[r["kind"]], bold=True)
        ws.cell(row=row, column=7).font = Font(color=tone[r["kind"]])
        for col, c in ((7, cur), (9, cur), (10, r["received_currency"] or cur)):
            ws.cell(row=row, column=col).number_format = number_format(c)
    ws.freeze_panes = ws.cell(row=top + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{top}:{get_column_letter(len(cols))}{top + len(rows)}"

    sm = wb.create_sheet("Summary")
    sm["A1"] = "Summary per currency"
    sm["A1"].font = Font(bold=True, size=13, color=ink)
    sm["A2"] = "Nothing is converted. A transfer moves money between your own accounts: neither money in nor money out."
    sm["A2"].font = Font(size=9, color=muted)
    heads = ["Currency", "Money in", "Money out", "Net", "Moved between accounts", "Transactions"]
    for i, h in enumerate(heads, 1):
        cell = sm.cell(row=4, column=i, value=h)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
        sm.column_dimensions[get_column_letter(i)].width = 24 if i == 5 else 16
    for n, (cur, s) in enumerate(summary(rows).items(), 5):
        for i, v in enumerate([cur, s["in"], s["out"], s["in"] - s["out"], s["moved"], s["count"]], 1):
            cell = sm.cell(row=n, column=i, value=v)
            if 2 <= i <= 5:
                cell.number_format = number_format(cur)
        sm.cell(row=n, column=2).font = Font(color="047857")
        sm.cell(row=n, column=3).font = Font(color="B91C1C")
        sm.cell(row=n, column=4).font = Font(bold=True)
    wb.properties.creator = "CountWellOne"
    wb.properties.title = f"Transactions — {user.name}"
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
