import io
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

import models
from config import ENV_FILE

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
OFFLINE_URL = "postgresql+pg8000://offline:offline@127.0.0.1:5433/offline"


def alembic_config(url: str, output_buffer: io.StringIO | None = None) -> Config:
    config = Config(str(ALEMBIC_INI), output_buffer=output_buffer)
    # ConfigParser interpolation treats "%" as special (e.g. URL-encoded passwords).
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def get_test_database_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL") or dotenv_values(ENV_FILE).get("TEST_DATABASE_URL")


def test_single_migration_head():
    script = ScriptDirectory.from_config(alembic_config(OFFLINE_URL))

    assert len(script.get_heads()) == 1


def test_offline_upgrade_creates_all_model_tables():
    buffer = io.StringIO()

    command.upgrade(alembic_config(OFFLINE_URL, buffer), "head", sql=True)

    sql = buffer.getvalue()
    for table_name in models.Base.metadata.tables:
        assert f"CREATE TABLE {table_name}" in sql


@pytest.fixture
def test_database_url():
    url = get_test_database_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    # Guard against pointing the destructive downgrade at a non-test database.
    if not make_url(url).database.endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must point to a database whose name ends with '_test'")
    return url


def test_migrations_match_models_and_downgrade_cleanly(test_database_url):
    config = alembic_config(test_database_url)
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
    finally:
        engine.dispose()
