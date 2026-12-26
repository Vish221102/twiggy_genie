"""Regression tests for additive schema migrations on existing databases."""

from sqlalchemy import create_engine, inspect

from app.db import init_db, migrate_schema


def test_migrate_existing_order_confirmations_table_adds_approval_column():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE order_confirmations ("
                "id VARCHAR(48) PRIMARY KEY, "
                "requires_high_value_confirm BOOLEAN NOT NULL"
                ")"
            )
            connection.exec_driver_sql(
                "INSERT INTO order_confirmations (id, requires_high_value_confirm) "
                "VALUES ('cfm_existing', 1)"
            )

        applied = migrate_schema(engine)
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("order_confirmations")
        }

        assert "order_confirmations.high_value_approved_at" in applied
        assert "high_value_approved_at" in columns

        with engine.connect() as connection:
            existing_id = connection.exec_driver_sql(
                "SELECT id FROM order_confirmations"
            ).scalar_one()
        assert existing_id == "cfm_existing"

        # Re-running the migration must be harmless and make no duplicate change.
        assert migrate_schema(engine) == []
    finally:
        engine.dispose()


def test_migrate_schema_is_safe_when_order_confirmations_table_is_absent():
    engine = create_engine("sqlite://")
    try:
        assert migrate_schema(engine) == []
    finally:
        engine.dispose()


def test_init_db_upgrades_an_existing_database():
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE order_confirmations (id VARCHAR(48) PRIMARY KEY)"
            )

        init_db(engine)

        columns = {
            column["name"]
            for column in inspect(engine).get_columns("order_confirmations")
        }
        assert "high_value_approved_at" in columns
    finally:
        engine.dispose()
