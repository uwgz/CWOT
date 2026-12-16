"""A report as an .xlsx (openpyxl): one sheet per section, headed with the business and the report; amounts are real
numbers with a currency format."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.routes.business.reports.pdf import contact_lines, logo_bytes
from app.utils import money

BRAND = "0F6CBD"
HEAD_FILL = PatternFill("solid", fgColor=BRAND)
TOTAL_FILL = PatternFill("solid", fgColor="F3F6FA")
THIN = Side(style="thin", color="1F2328")
HAIR = Side(style="hair", color="D9DCE0")


def _sheet_title(title, used):
    """Excel sheet names: 31 characters, no []:*?/\\ and unique."""
    clean = "".join(ch for ch in title if ch not in '[]:*?/\\')[:31] or "Report"
    name, n = clean, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name = clean[:31 - len(suffix)] + suffix
        n += 1
    used.add(name.lower())
    return name


def _value(value, kind, currency):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value
    if kind == "money":
        return money.major_number(value, currency)
    if kind == "pct":
        return float(value) / 100
    return value


def _format(kind, currency):
    if kind == "money":
        return "#,##0.00;[Red]-#,##0.00" if money.decimals(currency) else "#,##0;[Red]-#,##0"
    if kind == "pct":
        return "0.0%"
    if kind == "int":
        return "#,##0"
    if kind == "date":
        return "dd mmm yyyy"
    return "General"


def render(report):
    business, currency = report.business, report.business.currency
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.title = f"{business.name} — {report.title} — {report.period}"
    wb.properties.creator = report.user.full_name if report.user else business.name
    used = set()
    logo = logo_bytes(business)
    contact = contact_lines(business)
    when = report.generated_at.strftime("%d %b %Y, %H:%M")
    by = f"{report.user.full_name} (@{report.user.username})" if report.user else ""

    for section in report.sections:
        ws = wb.create_sheet(_sheet_title(section.title, used))
        ncols = len(section.columns)
        # ---- who and what: rows 1–7, text from column B so the logo fits in A
        ws.column_dimensions["A"].width = 14
        lines = [(business.name, Font(bold=True, size=14)), (f"@{business.username}", Font(color="5F6670"))]
        lines += [(c, Font(color="5F6670", size=9)) for c in contact[:3]]
        for i, (text, font) in enumerate(lines, start=1):
            cell = ws.cell(row=i, column=2, value=text)
            cell.font = font
        right = max(ncols, 4)
        info = [(report.title, Font(bold=True, size=13, color=BRAND)), (report.period, Font(size=10)),
                (f"Made {when}", Font(color="5F6670", size=9)), (f"by {by}" if by else "", Font(color="5F6670", size=9)),
                (f"Amounts in {currency}", Font(color="5F6670", size=9))]
        for i, (text, font) in enumerate(info, start=1):
            cell = ws.cell(row=i, column=right + 1, value=text or None)
            cell.font = font
            cell.alignment = Alignment(horizontal="right")
        try:
            img = XLImage(BytesIO(logo))
            scale = min(64 / img.height, 96 / img.width, 1)
            img.width, img.height = int(img.width * scale), int(img.height * scale)
            ws.add_image(img, "A1")
        except Exception:                       # a picture Excel can't take never stops the report
            pass

        top = 8
        ws.cell(row=top, column=1, value=section.title).font = Font(bold=True, size=12)
        head_row = top + 1
        for i, col in enumerate(section.columns, start=1):
            cell = ws.cell(row=head_row, column=i, value=col.label)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = HEAD_FILL
            cell.alignment = Alignment(horizontal="right" if col.kind in ("money", "int", "pct") else "left",
                                       vertical="center", wrap_text=True)
        r = head_row
        for item in section.rows:
            cells, style = (item["cells"], item["style"]) if isinstance(item, dict) else (item, None)
            r += 1
            for i, (value, col) in enumerate(zip(cells, section.columns), start=1):
                cell = ws.cell(row=r, column=i, value=_value(value, col.kind, currency))
                cell.number_format = _format(col.kind, currency)
                cell.border = Border(bottom=HAIR)
                if style in ("total", "head", "sub"):
                    cell.font = Font(bold=True)
                if style == "total":
                    cell.fill = TOTAL_FILL
                    cell.border = Border(top=THIN, bottom=HAIR)
        if not section.rows:
            r += 1
            ws.cell(row=r, column=1, value="Nothing in this period.").font = Font(italic=True, color="5F6670")
        if section.note:
            ws.cell(row=r + 2, column=1, value=section.note).font = Font(italic=True, color="5F6670", size=9)

        for i, col in enumerate(section.columns, start=1):
            longest = max([len(col.label)] + [len(str(_value(c, col.kind, currency) or ""))
                                               for c in ((x["cells"] if isinstance(x, dict) else x)[i - 1] for x in section.rows)])
            ws.column_dimensions[get_column_letter(i)].width = max(12 if i > 1 else 14, min(46, longest + 4))
        ws.row_dimensions[head_row].height = 30
        ws.freeze_panes = ws.cell(row=head_row + 1, column=1)
        ws.print_title_rows = f"{head_row}:{head_row}"
        ws.page_setup.orientation = "landscape" if ncols > 6 else "portrait"
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToHeight = 0
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
