"""Make the database's tables on a new database (the first request after a deploy, or `flask init-db`).
The database starts empty: there is nothing old to convert. A later change to a table goes through Flask-Migrate."""
from app.extensions import db as _business_db

# Raise it when a table is added: the first request after a deploy then makes it.
SCHEMA_VERSION = "2026-12-24a"
_checked = False


def ensure_up_to_date(app):
    """Once per server instance: create_all() (only makes tables that don't exist yet)."""
    global _checked
    if _checked or not app.config.get("AUTO_SCHEMA", True):
        return
    from sqlalchemy.exc import SQLAlchemyError

    from app.models import SchemaMark

    mark = f"schema:{SCHEMA_VERSION}"
    db = _business_db
    try:
        if db.session.get(SchemaMark, mark) is not None:
            _checked = True
            return
    except SQLAlchemyError:
        db.session.rollback()                 # schema_marks is missing: create_all makes it
    try:
        db.create_all()
        db.session.add(SchemaMark(name=mark))
        db.session.commit()
        app.logger.warning("Database tables made (%s).", SCHEMA_VERSION)
    except SQLAlchemyError as exc:            # (another instance made them at the same moment)
        db.session.rollback()
        app.logger.warning("Database check: %s", exc)
    try:                                      # searching that forgives typos, and stays fast (utils/search.py)
        from app.utils.search import make_indexes

        with db.engine.begin() as connection:
            make_indexes(connection)
    except SQLAlchemyError as exc:            # a host without pg_trgm: searching works, without typo forgiving
        app.logger.warning("Search indexes not made: %s", exc)
    _checked = True
