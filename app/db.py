"""SQLAlchemy 2.0 database setup supporting both SQLite (local) and PostgreSQL (Neon/Supabase)."""

from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


connect_args = (
    {"check_same_thread": False}
    if settings.database_url.startswith("sqlite")
    else {}
)

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)


# Enforce foreign key constraints on SQLite
if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate_schema(target_engine=engine) -> list[str]:
    """Apply small, backwards-compatible migrations to an existing database.

    SQLAlchemy's create_all() creates missing tables, but it does not add
    new columns to tables that already exist.

    Keep additive migrations here so existing SQLite and PostgreSQL
    databases can be upgraded safely.
    """

    applied: list[str] = []

    with target_engine.begin() as connection:
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        dialect = target_engine.dialect.name

        if dialect not in {"sqlite", "postgresql"}:
            raise RuntimeError(
                f"Automatic schema migration is not configured "
                f"for database dialect '{dialect}'."
            )

        # --------------------------------------------------
        # Existing order confirmation migration
        # --------------------------------------------------

        if "order_confirmations" in tables:
            columns = {
                column["name"]
                for column in inspector.get_columns("order_confirmations")
            }

            if "high_value_approved_at" not in columns:
                column_type = (
                    "DATETIME NULL"
                    if dialect == "sqlite"
                    else "TIMESTAMP WITH TIME ZONE NULL"
                )

                connection.exec_driver_sql(
                    "ALTER TABLE order_confirmations "
                    f"ADD COLUMN high_value_approved_at {column_type}"
                )

                applied.append(
                    "order_confirmations.high_value_approved_at"
                )

        # --------------------------------------------------
        # Host Mode: Group Order Session migrations
        # --------------------------------------------------

        if "group_order_sessions" in tables:
            group_columns = {
                column["name"]
                for column in inspector.get_columns(
                    "group_order_sessions"
                )
            }

            migrations = {
                "host_pin_hash": (
                    "VARCHAR(255) NOT NULL DEFAULT ''"
                ),
                "pin_failed_attempts": (
                    "INTEGER NOT NULL DEFAULT 0"
                ),
                "pin_locked_until": (
                    "DATETIME NULL"
                    if dialect == "sqlite"
                    else "TIMESTAMP WITH TIME ZONE NULL"
                ),
            }

            for column_name, column_definition in migrations.items():
                if column_name not in group_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE group_order_sessions "
                        f"ADD COLUMN {column_name} {column_definition}"
                    )

                    applied.append(
                        f"group_order_sessions.{column_name}"
                    )

    return applied


def init_db(target_engine=engine) -> None:
    """Create missing tables and apply additive schema migrations."""

    from app import models  # noqa: F401

    Base.metadata.create_all(bind=target_engine)
    migrate_schema(target_engine)