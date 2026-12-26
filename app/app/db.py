"""SQLAlchemy 2.0 database setup supporting both SQLite (local) and PostgreSQL (Neon/Supabase)."""

from collections.abc import Generator
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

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


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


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

    SQLAlchemy's ``create_all`` creates missing tables, but it does not add new
    columns to tables that already exist. Keep these additive migrations here
    so local SQLite databases created by earlier versions upgrade on startup.
    """
    applied: list[str] = []

    with target_engine.begin() as connection:
        inspector = inspect(connection)
        if "order_confirmations" not in inspector.get_table_names():
            return applied

        columns = {
            column["name"]
            for column in inspector.get_columns("order_confirmations")
        }

        if "high_value_approved_at" not in columns:
            dialect = target_engine.dialect.name
            if dialect == "sqlite":
                connection.exec_driver_sql(
                    "ALTER TABLE order_confirmations "
                    "ADD COLUMN high_value_approved_at DATETIME NULL"
                )
            elif dialect == "postgresql":
                connection.exec_driver_sql(
                    "ALTER TABLE order_confirmations "
                    "ADD COLUMN IF NOT EXISTS high_value_approved_at "
                    "TIMESTAMP WITH TIME ZONE NULL"
                )
            else:
                raise RuntimeError(
                    "Automatic schema migration is not configured for "
                    f"database dialect '{dialect}'."
                )
            applied.append("order_confirmations.high_value_approved_at")

    return applied


def init_db(target_engine=engine) -> None:
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=target_engine)
    migrate_schema(target_engine)
