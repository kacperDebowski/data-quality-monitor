import pytest
from pydantic import ValidationError

from config import Settings

DB_URL = "postgresql+pg8000://user:secret@127.0.0.1:5433/db"


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6380/1")

    settings = Settings(_env_file=None)

    assert settings.database_url == DB_URL
    assert settings.redis_url == "redis://127.0.0.1:6380/1"


def test_cors_origins_are_split_on_commas(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, http://127.0.0.1:5173,")

    settings = Settings(_env_file=None)

    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_defaults_without_optional_variables(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)

    settings = Settings(_env_file=None)

    assert settings.redis_url == "redis://127.0.0.1:6379/0"
    assert settings.cors_origins == ["http://localhost:5173"]


def test_missing_database_url_is_rejected(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_read_from_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"DATABASE_URL={DB_URL}\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.database_url == DB_URL


def test_short_jwt_secret_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("JWT_SECRET_KEY", "za-krotki")

    with pytest.raises(ValidationError, match="co najmniej 32 znaki"):
        Settings(_env_file=None)


def test_missing_jwt_secret_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.delenv("JWT_SECRET_KEY")

    with pytest.raises(ValidationError, match="jwt_secret_key"):
        Settings(_env_file=None)


def test_source_host_map_is_parsed(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("SOURCE_HOST_MAP", " 127.0.0.1:5433=postgres:5432, LOCALHOST:5433=db:5432,")

    settings = Settings(_env_file=None)

    assert settings.source_host_map == {
        "127.0.0.1:5433": "postgres:5432",
        "localhost:5433": "db:5432",
    }


def test_source_host_map_is_empty_by_default(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.delenv("SOURCE_HOST_MAP", raising=False)

    assert Settings(_env_file=None).source_host_map == {}


@pytest.mark.parametrize(
    "value",
    ["127.0.0.1:5433", "127.0.0.1=postgres:5432", "127.0.0.1:5433=postgres:x", ":5433=db:5432"],
)
def test_invalid_source_host_map_is_rejected_in_polish(monkeypatch, value):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("SOURCE_HOST_MAP", value)

    with pytest.raises(ValidationError, match="SOURCE_HOST_MAP musi mieć postać host:port"):
        Settings(_env_file=None)
