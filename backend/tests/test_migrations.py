import io

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from conftest import make_alembic_config
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError

import models
from config import get_settings

OFFLINE_URL = "postgresql+pg8000://offline:offline@127.0.0.1:5433/offline"
INITIAL_REVISION = "b63035917731"
ENCRYPTION_REVISION = "0dafe3cfe84e"
PLAIN_URI = "postgresql://reader:s3cret@127.0.0.1:5433/source_db"


def test_single_migration_head():
    script = ScriptDirectory.from_config(make_alembic_config(OFFLINE_URL))

    assert len(script.get_heads()) == 1


def test_offline_initial_migration_creates_base_tables():
    # Later migrations move data and need a live connection; the full schema is compared
    # online in test_migrations_match_models_and_downgrade_cleanly.
    buffer = io.StringIO()

    command.upgrade(make_alembic_config(OFFLINE_URL, buffer), INITIAL_REVISION, sql=True)

    sql = buffer.getvalue()
    for table_name in ("database_connections", "validation_rules", "rule_execution_history"):
        assert f"CREATE TABLE {table_name}" in sql


def test_migrations_match_models_and_downgrade_cleanly(test_database_url):
    config = make_alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "head")

        with engine.connect() as connection:
            diff = compare_metadata(
                MigrationContext.configure(connection, opts={"compare_type": True}),
                models.Base.metadata,
            )
        assert diff == []

        command.downgrade(config, "base")

        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
        with engine.connect() as connection:
            enum_types = connection.scalars(
                text("SELECT typname FROM pg_type WHERE typtype = 'e'")
            ).all()
        assert not {"notificationchanneltype", "deliverystatus"} & set(enum_types)
    finally:
        engine.dispose()


def test_connection_uri_encryption_migration_preserves_data(test_database_url):
    config = make_alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    fernet = Fernet(get_settings().fernet_key)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, INITIAL_REVISION)
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO database_connections (name, connection_uri) VALUES (:n, :u)"),
                {"n": "source", "u": PLAIN_URI},
            )

        command.upgrade(config, ENCRYPTION_REVISION)

        with engine.connect() as connection:
            token = connection.execute(
                text("SELECT connection_uri_encrypted FROM database_connections")
            ).scalar_one()
        assert "s3cret" not in token
        assert fernet.decrypt(token.encode()).decode() == PLAIN_URI

        command.downgrade(config, INITIAL_REVISION)

        with engine.connect() as connection:
            restored = connection.execute(
                text("SELECT connection_uri FROM database_connections")
            ).scalar_one()
        assert restored == PLAIN_URI
    finally:
        engine.dispose()
        command.downgrade(config, "base")


RULE_FIELDS_REVISION = "3b11ccd6a3d3"


def seed_rules_before_rule_fields(engine) -> None:
    token = Fernet(get_settings().fernet_key).encrypt(PLAIN_URI.encode()).decode()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO database_connections (id, name, connection_uri_encrypted) "
                "VALUES (1, 'source', :token)"
            ),
            {"token": token},
        )
        connection.execute(
            text(
                "INSERT INTO validation_rules (id, database_id, name, rule_type, target_table, "
                "target_column, custom_sql) VALUES "
                "(1, 1, 'nulls', 'BUILT_IN', 'customers', 'email', NULL), "
                "(2, 1, 'custom', 'CUSTOM_SQL', 'orders', NULL, 'SELECT 0')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO rule_execution_history (rule_id, status, result_value) "
                "VALUES (1, 'FAILED', 7)"
            )
        )


def test_rule_fields_migration_backfills_existing_rows(test_database_url):
    config = make_alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, ENCRYPTION_REVISION)
        seed_rules_before_rule_fields(engine)

        command.upgrade(config, RULE_FIELDS_REVISION)

        with engine.connect() as connection:
            rules = connection.execute(
                text(
                    "SELECT id, check_type, dimension, parameters::text, max_anomaly_ratio, "
                    "weight, is_active FROM validation_rules ORDER BY id"
                )
            ).all()
            history = connection.execute(
                text("SELECT anomaly_count, trigger, is_outlier FROM rule_execution_history")
            ).one()
        assert [tuple(rule) for rule in rules] == [
            (1, "NULL_CHECK", "COMPLETENESS", "{}", 0.0, 1.0, True),
            (2, None, "CONSISTENCY", "{}", 0.0, 1.0, True),
        ]
        assert tuple(history) == (7, "MANUAL", False)

        command.downgrade(config, ENCRYPTION_REVISION)

        with engine.connect() as connection:
            restored = connection.execute(
                text("SELECT result_value FROM rule_execution_history")
            ).scalar_one()
        assert restored == 7
    finally:
        engine.dispose()
        command.downgrade(config, "base")


def test_rule_fields_migration_stops_on_custom_sql_without_query(test_database_url):
    config = make_alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    try:
        command.downgrade(config, "base")
        command.upgrade(config, ENCRYPTION_REVISION)
        seed_rules_before_rule_fields(engine)
        with engine.begin() as connection:
            connection.execute(text("UPDATE validation_rules SET custom_sql = NULL WHERE id = 2"))

        with pytest.raises(RuntimeError, match="bez zapytania custom_sql nie spełniają"):
            command.upgrade(config, RULE_FIELDS_REVISION)
    finally:
        engine.dispose()
        command.downgrade(config, "base")


PROFILING_REVISION = "b4497e3e9166"
NOTIFICATIONS_REVISION = "f594ce4bbd4b"


def enum_exists(connection, name: str) -> bool:
    return connection.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_type WHERE typname = :name)"), {"name": name}
    ).scalar_one()


def test_notifications_migration_adds_threshold_and_events(test_database_url):
    config = make_alembic_config(test_database_url)
    engine = create_engine(test_database_url)
    token = Fernet(get_settings().fernet_key).encrypt(PLAIN_URI.encode()).decode()
    try:
        command.downgrade(config, "base")
        command.upgrade(config, PROFILING_REVISION)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO database_connections (id, name, connection_uri_encrypted) "
                    "VALUES (1, 'source', :token)"
                ),
                {"token": token},
            )

        command.upgrade(config, NOTIFICATIONS_REVISION)

        with engine.begin() as connection:
            assert (
                connection.execute(
                    text("SELECT dqs_alert_threshold FROM database_connections WHERE id = 1")
                ).scalar_one()
                is None
            )
            assert enum_exists(connection, "notificationkind")
            connection.execute(text("UPDATE database_connections SET dqs_alert_threshold = 0.5"))
            connection.execute(
                text(
                    "INSERT INTO notifications (database_id, kind, message, created_at) "
                    "VALUES (1, 'DQS_BELOW_THRESHOLD', 'spadek', now())"
                )
            )
        # pg8000 reports check violations (SQLSTATE 23514) as ProgrammingError.
        with pytest.raises(DatabaseError, match="dqs_alert_threshold_range"):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE database_connections SET dqs_alert_threshold = 1.5")
                )

        command.downgrade(config, PROFILING_REVISION)

        with engine.connect() as connection:
            assert not enum_exists(connection, "notificationkind")
            assert (
                connection.execute(text("SELECT name FROM database_connections")).scalar_one()
                == "source"
            )
        assert "notifications" not in inspect(engine).get_table_names()
        columns = {column["name"] for column in inspect(engine).get_columns("database_connections")}
        assert "dqs_alert_threshold" not in columns
    finally:
        engine.dispose()
        command.downgrade(config, "base")
