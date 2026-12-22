"""An order's receipt as a PDF, the way a 58 mm receipt printer prints it (business/sales/receipt.html, paper 58):
emailed to a known customer when their order is made. The page is 58 mm wide and as long as the receipt."""
import os
from io import BytesIO

from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from config import BASE_DIR

MONO, MONO_BOLD = "CountwellMono", "CountwellMono-Bold"
WIDTH = 58 * mm
SIDE, TOP, BOTTOM = 3 * mm, 4 * mm, 6 * mm
SMALL, BODY, NAME, TOTAL = 6.9, 7.8, 10.5, 11.2           # the printed receipt's sizes (10.5px body on 58 mm)


def _fonts():
    if MONO not in pdfmetrics.getRegisteredFontNames():
        fonts = os.path.join(BASE_DIR, "app", "assets", "fonts")
        pdfmetrics.registerFont(TTFont(MONO, os.path.join(fonts, "DejaVuSansMono.ttf")))
        pdfmetrics.registerFont(TTFont(MONO_BOLD, os.path.join(fonts, "DejaVuSansMono-Bold.ttf")))


class _Roll:
    """Draws top to bottom; measuring first (c=None) tells how long the paper must be."""

    def __init__(self, c=None, height=0):
        self.c, self.y = c, height - TOP
        self.inner = WIDTH - 2 * SIDE

    def _text(self, x, text, font, size, align="left"):
        if self.c is None:
            return
        self.c.setFont(font, size)
        if align == "center":
            self.c.drawCentredString(x, self.y, text)
        elif align == "right":
            self.c.drawRightString(x, self.y, text)
        else:
            self.c.drawString(x, self.y, text)

    def gap(self, points):
        self.y -= points

    def center(self, text, size=SMALL, bold=False):
        font = MONO_BOLD if bold else MONO
        for line in simpleSplit(text, font, size, self.inner):
            self.y -= size * 1.32
            self._text(WIDTH / 2, line, font, size, "center")

    def left(self, text, size=BODY, bold=False):
        font = MONO_BOLD if bold else MONO
        for line in simpleSplit(text, font, size, self.inner):
            self.y -= size * 1.32
            self._text(SIDE, line, font, size)

    def row(self, label, value, size=SMALL, bold=False):
        """Label on the left, value on the right; a long value goes on under it, kept to the right."""
        font = MONO_BOLD if bold else MONO
        room = self.inner - pdfmetrics.stringWidth(label + "  ", font, size)
        lines = simpleSplit(value, font, size, max(room, self.inner * 0.4)) or [""]
        self.y -= size * 1.32
        self._text(SIDE, label, font, size)
        for n, line in enumerate(lines):
            if n:
                self.y -= size * 1.32
            self._text(WIDTH - SIDE, line, font, size, "right")

    def three(self, first, middle, last, last_width, size=SMALL):
        """A tax line: its name, the amount it is on, the tax (the last two in right-aligned columns)."""
        self.y -= size * 1.32
        self._text(SIDE, first, MONO, size)
        self._text(WIDTH - SIDE - last_width - 2.5 * mm, middle, MONO, size, "right")
        self._text(WIDTH - SIDE, last, MONO, size, "right")

    def dashed(self):
        self.y -= 2.2 * mm
        if self.c is not None:
            self.c.setDash(1.6, 1.2)
            self.c.setLineWidth(0.5)
            self.c.line(SIDE, self.y + 1, WIDTH - SIDE, self.y + 1)
            self.c.setDash()
        self.y -= 1.0 * mm

    def logo(self, data):
        img = ImageReader(BytesIO(data))
        w, h = img.getSize()
        scale = min(self.inner * 0.6 / w, 18 * mm / h)
        self.y -= h * scale
        if self.c is not None:
            self.c.drawImage(img, (WIDTH - w * scale) / 2, self.y, w * scale, h * scale, mask="auto")
        self.y -= 2 * mm


def _draw(roll, sale, business, company, made, sent, payments, returns, credited, country, rate_text, fmt):
    cur = business.currency
    money = lambda v: fmt(v, cur)                                                   # noqa: E731
    if company.logo_version and company.logo:
        roll.logo(company.logo)
    roll.center(business.name, NAME, bold=True)
    for text in (business.info("contact_address"),
                 f"Tel: {business.info('contact_phone')}" if business.info("contact_phone") else "",
                 business.info("contact_email"),
                 f"{country['tax_id']}: {business.info('tax_id')}" if business.info("tax_id") else ""):
        if text:
            roll.center(text)
    roll.dashed()
    roll.center("RECEIPT", BODY * 1.15, bold=True)
    roll.dashed()
    roll.row("Receipt no.", sale.invoice_no or "", bold=True)
    roll.row("Date", sale.sold_on.strftime("%d/%m/%Y") + (f" {made:%H:%M}" if made.date() == sale.sold_on else ""))
    if sale.customer_name and sale.customer_name.lower() != "walk-in customer":
        roll.row("Customer", sale.customer_name)
    if sale.created_by:
        roll.row("Served by", sale.created_by.full_name)
    roll.dashed()

    taxed = sale.taxes
    for i in sale.items:
        roll.gap(1.2 * mm)
        roll.left(i.product_name, BODY, bold=True)
        amount = money(i.quantity * i.unit_price) + (f" {i.tax_code or ''}" if taxed else "")
        roll.row(f"{i.quantity:,} × {money(i.unit_price)}", amount, BODY)
    roll.dashed()
    roll.row("TOTAL", f"{money(sale.total)} {cur}", TOTAL, bold=True)
    if taxed:
        roll.gap(1 * mm)
        width = max(pdfmetrics.stringWidth(t, MONO, SMALL) for t in ["Tax", *(money(x[4]) for x in taxed)])
        roll.three("Tax", "On", "Tax", width)
        for code, name, bp, amount, tax in taxed:
            label = f"{code + ' ' if code else ''}{name}"
            if bp is not None and name.lower() != "exempt":
                label += f" {rate_text(bp)}"
            roll.three(label, money(amount), money(tax), width)
        roll.gap(1 * mm)
        roll.row("Total excluding tax", money(sale.total - sale.tax_total))
        roll.row("Total tax", money(sale.tax_total), bold=True)
    roll.dashed()
    later = sum(p.amount for p in payments)
    if payments or credited:
        roll.row(f"Paid {sale.sold_on:%d/%m/%Y}", money(sale.paid - later - credited))
        for p in payments:
            roll.row(f"Paid {p.occurred_on:%d/%m/%Y}", money(p.amount))
    else:
        roll.row("Paid", money(sale.paid))
    for r in returns:
        roll.row(f"Returned {r.occurred_on:%d/%m/%Y}", f"−{money(r.refund)}")
    if sale.pending:
        roll.row("Still to pay", f"{money(sale.pending)} {cur}", BODY, bold=True)
    roll.dashed()
    roll.center(company.receipt_footer or "Thank you for your business!")
    if company.vat_registered and country.get("not_official"):
        roll.gap(1.5 * mm)
        roll.center(country["not_official"])
    roll.gap(2 * mm)
    roll.center(f"Sent {sent:%d/%m/%Y %H:%M} · CountWellOne")


def receipt_pdf(sale, business, made, sent, payments=(), returns=(), credited=0):
    """The receipt's PDF bytes. made / sent: local times (when the order was made, when this is sent)."""
    from app.utils.money import fmt
    from app.utils.taxes import rate_text

    _fonts()
    company = business.company
    args = (sale, business, company, made, sent, list(payments), list(returns), credited, company.country_info,
            rate_text, fmt)
    probe = _Roll(height=0)
    _draw(probe, *args)
    height = -probe.y + BOTTOM
    out = BytesIO()
    c = canvas.Canvas(out, pagesize=(WIDTH, height))
    c.setTitle(f"Receipt {sale.invoice_no} · {business.name}")
    c.setAuthor(business.name)
    _draw(_Roll(c, height), *args)
    c.showPage()
    c.save()
    return out.getvalue()
