"""Keep the database's tables, columns and indexes in step with the models (create_all() only makes new tables).
New columns must allow empty values."""
from sqlalchemy import inspect, text

from app.extensions import db as _business_db


def columns_of_every_table(db):
    """{table: {column: type}}, in one query."""
    found = inspect(db.engine).get_multi_columns()            # {(schema, table): [columns]}
    return {table: {c["name"]: c["type"] for c in columns} for (_, table), columns in found.items()}


def add_missing_columns(database=None):
    """Add every model column the database lacks. Returns ['table.column']."""
    db = database or _business_db
    existing = columns_of_every_table(db)
    dialect = db.engine.dialect
    added, statements = [], []
    for table in db.metadata.sorted_tables:
        if table.name not in existing:
            continue
        have = existing[table.name]
        for column in table.columns:
            if column.name in have:
                continue
            if not column.nullable:
                raise RuntimeError(f"{table.name}.{column.name} can't be added automatically (it may not be empty).")
            statements.append(add_column_statement(table.name, column.name, column.type.compile(dialect=dialect),
                                                   dialect.name))
            added.append(f"{table.name}.{column.name}")
    _run_at_once(db, statements)
    return added


def add_column_statement(table, column, kind, dialect_name):
    """IF NOT EXISTS on PostgreSQL: another server instance may add the same column at the same time."""
    if_missing = "IF NOT EXISTS " if dialect_name == "postgresql" else ""
    return f'ALTER TABLE "{table}" ADD COLUMN {if_missing}"{column}" {kind}'


def _run_at_once(db, statements):
    """All ALTERs in one short transaction, after the looking (Neon ends idle open transactions)."""
    db.session.commit()
    if statements:
        with db.engine.begin() as conn:
            for sql in statements:
                conn.execute(text(sql))


def add_missing_indexes(database=None):
    """Create every model index the database lacks. Returns their names."""
    db = database or _business_db
    found = inspect(db.engine).get_multi_indexes()
    existing = {table: {i["name"] for i in indexes} for (_, table), indexes in found.items()}
    made = []
    for table in db.metadata.sorted_tables:
        if table.name not in existing:
            continue
        have = existing[table.name]
        for index in table.indexes:
            if index.name and index.name not in have:
                index.create(bind=db.engine, checkfirst=True)
                made.append(index.name)
    return made


def product_names_per_kind(database=None):
    """A made product may share a bought one's name (Manufacture): the products' name rule becomes (business, name,
    made) on a database made before it. (A type is part of the name: "Cement Type 1".) Products from before have no "made": they were bought. PostgreSQL only."""
    db = database or _business_db
    if db.engine.dialect.name != "postgresql":
        return False
    with db.engine.begin() as conn:
        cols = conn.execute(text(
            "SELECT array_agg(a.attname ORDER BY a.attname) FROM pg_constraint c "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey) "
            "WHERE c.conname = 'uq_products_business_name'")).scalar()
        if cols and "made" in cols:
            return False
        conn.execute(text("UPDATE products SET made = false WHERE made IS NULL"))
        conn.execute(text("ALTER TABLE products DROP CONSTRAINT IF EXISTS uq_products_business_name"))
        conn.execute(text("ALTER TABLE products ADD CONSTRAINT uq_products_business_name UNIQUE (business_id, name, made)"))
    return True


# Raise it when a table, column or index is added: the first request after a deploy then adds it.
SCHEMA_VERSION = "2026-12-18e"
_checked = False


def ensure_up_to_date(app):
    """Once per server instance."""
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
        try:
            add_missing_columns()
        except SQLAlchemyError:               # another instance added them first
            db.session.rollback()
        try:
            add_missing_indexes()
        except SQLAlchemyError:
            db.session.rollback()
        try:
            product_names_per_kind()
        except SQLAlchemyError:
            db.session.rollback()
        db.session.add(SchemaMark(name=mark))
        db.session.commit()
        app.logger.warning("Database brought up to date (%s).", SCHEMA_VERSION)
    except SQLAlchemyError as exc:
        db.session.rollback()
        app.logger.warning("Database update check: %s", exc)
    _checked = True
