"""Financial reports: PDF and Excel, with the business's name, @username, contact details and logo."""
from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from app.extensions import db
from app.models import Business, Role
from app.routes.business.finance.profit import profit_summary
from app.routes.business.reports.data import REPORTS
from tests.business.test_branding import picture, upload
from tests.business.test_finance import money
from tests.business.test_sales import add_product, sale_data

URL = "/kigaliretail/reports/"


def get(client, report="profit", fmt="pdf", **args):
    return client.get(URL + "download", query_string={"report": report, "format": fmt, "period": "this_month", **args})


def busy(client, make_user, sign_in):
    user = make_user()
    rice = add_product(user, qty=100, price=46000, cost=38000)
    business = db.session.get(Business, user.business_id)
    business.contact_phone, business.contact_email = "+250 788 000 000", "info@kigali.rw"
    db.session.commit()
    sign_in()
    client.post("/kigaliretail/sales/new", data=sale_data([(rice.id, 10, 46000)]))
    client.post("/kigaliretail/finance/expense", data=money("expense", amount="60000", category="Rent & utilities"))
    return user


def test_every_report_as_pdf_and_excel(client, make_user, sign_in):
    busy(client, make_user, sign_in)
    for key in REPORTS:
        for fmt in ("pdf", "xlsx"):
            res = get(client, key, fmt)
            assert res.status_code == 200, (key, fmt)
            assert res.headers["Content-Disposition"].startswith("attachment;")
            assert f"kigaliretail-{key}-" in res.headers["Content-Disposition"]
            if fmt == "pdf":
                assert res.data.startswith(b"%PDF")
            else:
                assert load_workbook(BytesIO(res.data)).sheetnames


def test_excel_numbers_match_profit_and_loss(client, make_user, sign_in):
    user = busy(client, make_user, sign_in)
    wb = load_workbook(BytesIO(get(client, "profit", "xlsx").data))
    ws = wb["Profit and loss"]
    assert ws["B1"].value == "Kigali Retail" and ws["B2"].value == "@kigaliretail"
    assert "+250 788 000 000" in ws["B3"].value
    lines = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=2).value for r in range(10, ws.max_row + 1)}
    s = profit_summary(user.business_id, date.today().replace(day=1))
    assert lines["Sales (S)"] == s["sales"] == 460000
    assert lines["Cost of goods sold (COGS)"] == -380000
    assert lines["Net profit (NP = GP + O − OpEx − W)"] == s["net"] == 460000 - 380000 - 60000


def test_the_business_logo_is_on_the_report(client, make_user, sign_in):
    busy(client, make_user, sign_in)
    upload(client, "/kigaliretail/settings/logo", "logo", picture(color=(200, 30, 30, 255)))
    wb = load_workbook(BytesIO(get(client, "sales", "xlsx").data))
    assert wb["Orders"]._images                                     # the logo is in the sheet
    assert get(client, "sales", "pdf").data.count(b"/Subtype /Image") >= 1


def test_custom_dates(client, make_user, sign_in):
    busy(client, make_user, sign_in)
    today = date.today().isoformat()
    assert get(client, "sales", "pdf", period="custom", start=today, end=today).status_code == 200
    res = get(client, "sales", "pdf", period="custom", start=today, end="2000-01-01")
    assert res.status_code == 422 and b"before the start date" in res.data


def test_who_gets_which_report(client, make_user, sign_in):
    make_user()
    make_user(username="aline.m", role=Role.MANAGER, name="Aline M")
    make_user(username="marie.u", role=Role.STAFF, name="Marie U")
    sign_in(username="aline.m")
    page = client.get(URL).get_data(as_text=True)
    assert 'value="sales"' in page and 'value="profit"' not in page and 'value="salaries"' not in page
    assert get(client, "sales").status_code == 200 and get(client, "stock", "xlsx").status_code == 200
    assert get(client, "profit").status_code == 403 and get(client, "full").status_code == 403
    client.post("/firm/logout")
    sign_in(username="marie.u")
    assert client.get(URL).status_code == 403 and get(client, "sales").status_code == 403


def test_one_button_makes_reports_and_the_rest_explains(client, make_user, sign_in):
    make_user()
    sign_in()
    page = client.get(URL).get_data(as_text=True)
    assert page.count('data-open-modal="reportModal"') == 1 and "data-report=" not in page
    assert "Always as of today, whatever period you choose" in page and "Choose a report…" in page
    res = client.get(URL + "download", query_string={"report": "", "period": "this_month", "format": "pdf"})
    assert res.status_code == 422 and b"Choose a report." in res.data


def get_data(client, key, fmt="pdf", **args):
    return client.get(URL + "data", query_string={"data": key, "format": fmt, "period": "this_month", **args})


def test_every_data_download_as_pdf_and_excel(client, make_user, sign_in):
    from app.routes.business.reports.exports import EXPORTS

    busy(client, make_user, sign_in)
    for key in EXPORTS:
        for fmt in ("pdf", "xlsx"):
            res = get_data(client, key, fmt)
            assert res.status_code == 200, (key, fmt)
            assert res.headers["Content-Disposition"].startswith("attachment;") and f"-{key}-data-" in res.headers["Content-Disposition"]
    sheets = load_workbook(BytesIO(get_data(client, "sales", "xlsx").data)).sheetnames
    assert sheets == ["Orders", "Items sold"]
    book = load_workbook(BytesIO(get_data(client, "transactions", "xlsx").data))
    values = [c.value for row in book["Transactions"].iter_rows() for c in row]
    assert "Rent & utilities" in values


def test_data_downloads_need_a_choice_and_the_right_role(client, make_user, sign_in):
    make_user()
    make_user(username="mgr", role=Role.MANAGER, name="Mia M", email="mia@example.com")
    sign_in()
    page = client.get(URL).get_data(as_text=True)
    assert 'id="dataForm"' in page and "Choose what to download…" in page
    res = client.get(URL + "data", query_string={"data": "", "format": "pdf"})
    assert res.status_code == 422 and b"Choose what to download." in res.data
    assert get_data(client, "nothing").status_code == 404
    assert get_data(client, "employees", period="custom", start="2026-11-10", end="2026-11-01").status_code == 422
    client.post("/firm/logout")
    sign_in(username="mgr")
    assert get_data(client, "stock").status_code == 200
    assert get_data(client, "transactions").status_code == 403          # Finance is for administrators
    assert 'value="transactions"' not in client.get(URL).get_data(as_text=True)
