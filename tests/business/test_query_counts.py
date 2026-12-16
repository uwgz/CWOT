"""Speed: a page asks the database the same number of questions whether it shows 2 rows or 12.

A page that asked once more per row ("N+1") gets slower with every sale, product or person, and on a database
far away each question costs time. Run with -s to see each page's count:  pytest tests/business/test_query_counts.py -s
"""
from contextlib import contextmanager

from sqlalchemy import event

from app.extensions import db
from app.models import Role
from tests.business.test_finance import money
from tests.business.test_sales import add_product, sale_data

B = "/kigaliretail"
PAGES = ["/dashboard/", "/sales/", "/stock/", "/finance/", "/employees/", "/documents/", "/reports/", "/reports/punch/",
         "/notes/", "/surveys/", "/settings/", "/org-chart/", "/work-reports/", "/notifications/"]


@contextmanager
def counting():
    seen = []

    def count(conn, cursor, statement, *args):
        seen.append(statement)

    event.listen(db.engine, "before_cursor_execute", count)
    try:
        yield seen
    finally:
        event.remove(db.engine, "before_cursor_execute", count)


def queries(client, path):
    client.get(B + path)                          # once first: the daily things (last seen, reminders) are done
    with counting() as seen:
        res = client.get(B + path)
    assert res.status_code == 200, path
    return len(seen)


def add_rows(client, user, start, n):
    for i in range(start, start + n):
        p = add_product(user, name=f"Product {i:02d}", qty=100, sku=f"PROD{1000 + i}")
        client.post(B + "/sales/new", data=sale_data([(p.id, 2, 46000)], customer=f"Customer {i}"))
        client.post(B + "/finance/expense", data=money("expense", amount="1000", description=f"Expense {i}"))
        client.post(B + "/employees/new", data={"first_name": f"Person{i}", "last_name": "Habimana",
                                                "email": f"person{i}@example.com", "phone": "+250788000111",
                                                "job_title": "Cashier", "start_date": "2026-11-05", "salary": "100000",
                                                "access": Role.STAFF})


def test_pages_do_not_ask_once_per_row(client, make_user, sign_in):
    user = make_user()
    sign_in()
    add_rows(client, user, 0, 2)
    few = {path: queries(client, path) for path in PAGES}
    add_rows(client, user, 2, 10)
    many = {path: queries(client, path) for path in PAGES}
    print("\nDatabase questions per page (2 rows → 12 rows):")
    for path in PAGES:
        print(f"  {path:<20} {few[path]:>3} → {many[path]:>3}")
    grew = {path: (few[path], many[path]) for path in PAGES if many[path] > few[path]}
    assert not grew, f"these pages ask once more per row: {grew}"
