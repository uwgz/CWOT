"""Creates every table, column, index and rule CountWellOne needs, in PostgreSQL, without touching your data.

    python create_tables.py

Run it from the project folder (it reads DATABASE_URL from .env, like the app). It runs create_tables.sql, which must
be next to it. Safe on a database that already has data and safe to run again: a missing table or column is added,
a column that is too short is made longer, and nothing is ever dropped, deleted, shortened or overwritten. Anything
your data does not allow yet (two rows with the same value where it must be unique, say) is skipped and listed.
Everything runs in one go: if something unexpected fails, nothing at all is changed.

Back up the database first all the same:
    pg_dump "%DATABASE_URL%" -Fc -f countwell-backup.dump        (Windows)
    pg_dump "$DATABASE_URL" -Fc -f countwell-backup.dump         (Mac, Linux)
"""
import os
import sys
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent


def database_url():
    try:
        from dotenv import load_dotenv

        load_dotenv(HERE / ".env")
    except ImportError:
        pass
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Put it in .env (as for the app) or set it before running this.")
    for prefix in ("postgresql+psycopg://", "postgresql+psycopg2://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql://" + url[len(prefix):]
    if not url.startswith("postgresql://"):
        sys.exit("This is for PostgreSQL: DATABASE_URL should start with postgresql://")
    return url


def count_tables(conn):
    return conn.execute("SELECT count(*) FROM information_schema.tables "
                        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'").fetchone()[0]


def main():
    sql_file = HERE / "create_tables.sql"
    if not sql_file.exists():
        sys.exit(f"{sql_file.name} must be in the same folder as this file.")
    url = database_url()
    notes = []
    with psycopg.connect(url, autocommit=True) as conn:
        conn.add_notice_handler(lambda n: notes.append(n.message_primary))
        where = conn.execute("SELECT current_database(), current_schema()").fetchone()
        before = count_tables(conn)
        print(f"Database {where[0]} (schema {where[1]}): {before} tables before.")
        try:
            conn.execute(sql_file.read_text(encoding="utf-8"))     # BEGIN … COMMIT inside: all or nothing
        except psycopg.Error as exc:
            conn.execute("ROLLBACK")
            sys.exit(f"Stopped, nothing was changed: {exc}")
        after = count_tables(conn)
    print(f"Done: {after} tables now ({after - before} new).")
    changed = [n for n in notes if n.startswith(("Made longer", "Made unlimited", "Made bigger"))]
    skipped = [n for n in notes if n.startswith("Skipped")]
    for n in changed:
        print("  " + n)
    if skipped:
        print(f"\n{len(skipped)} rule(s) your data does not allow yet (everything else is in place):")
        for n in skipped:
            print("  " + n)
        print("Fix those rows (for example two products with the same SKU), then run this again.")


if __name__ == "__main__":
    main()
