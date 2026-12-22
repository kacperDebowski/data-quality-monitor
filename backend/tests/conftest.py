import io
import os
from pathlib import Path

from cryptography.fernet import Fernet

# Must be set before application modules are imported; the engine is created lazily,
# so no connection is attempted.
os.environ.setdefault("DATABASE_URL", "postgresql+pg8000://test:test@127.0.0.1:5433/test_db")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
os.environ.setdefault("FERNET_KEY", Fernet.generate_key().decode())
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-with-at-least-32-characters")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from config import ENV_FILE  # noqa: E402

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
APP_TABLES = (
    "rule_execution_history",
    "validation_rules",
    "database_connections",
    "users",
)
TEST_PASSWORD = "haslo-testowe"


def make_alembic_config(url: str, output_buffer: io.StringIO | None = None) -> Config:
    config = Config(str(ALEMBIC_INI), output_buffer=output_buffer)
    # ConfigParser interpolation treats "%" as special (e.g. URL-encoded passwords).
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or dotenv_values(ENV_FILE).get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    # Guard against pointing destructive fixtures at a non-test database.
    if not make_url(url).database.endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must point to a database whose name ends with '_test'")
    return url


@pytest.fixture(scope="module")
def migrated_engine(test_database_url):
    config = make_alembic_config(test_database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine(test_database_url)
    yield engine
    engine.dispose()
    command.downgrade(config, "base")


@pytest.fixture
def session_factory(migrated_engine):
    yield sessionmaker(bind=migrated_engine, autoflush=False)
    with migrated_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {', '.join(APP_TABLES)} RESTART IDENTITY CASCADE"))


@pytest.fixture(scope="session")
def test_password() -> str:
    return TEST_PASSWORD


@pytest.fixture(scope="session")
def test_password_hash() -> str:
    from security import hash_password

    # Argon2 is deliberately slow, so the hash is computed once per test session.
    return hash_password(TEST_PASSWORD)


@pytest.fixture
def add_user(session_factory, test_password_hash):
    import models

    def add(role, email: str | None = None, is_active: bool = True):
        role = models.UserRole(role) if isinstance(role, str) else role
        with session_factory() as db:
            user = models.User(
                email=email or f"{role.value}@example.com",
                password_hash=test_password_hash,
                role=role,
                is_active=is_active,
            )
            db.add(user)
            db.commit()
            return user.id

    return add


@pytest.fixture
def client_as(session_factory, add_user):
    """Builds clients logged in with the given role; None gives an anonymous client."""
    from database import get_db
    from main import app
    from security import create_access_token

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    def make(role=None):
        if role is None:
            return TestClient(app)
        token = create_access_token(add_user(role))
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    yield make
    app.dependency_overrides.clear()


@pytest.fixture
def client(client_as):
    return client_as("admin")


SOURCE_SCHEMA = "dq_source"
# Known defects: email NULL x1, duplicate copies x2, bad format x1; age outside 0..150 x2;
# country_code without a match in countries x1. Six rows in total.
SOURCE_FIXTURE_SQL = f"""
CREATE SCHEMA {SOURCE_SCHEMA};
CREATE TABLE {SOURCE_SCHEMA}.countries (code text PRIMARY KEY);
INSERT INTO {SOURCE_SCHEMA}.countries VALUES ('PL'), ('DE');
CREATE TABLE {SOURCE_SCHEMA}.customers (
    id serial PRIMARY KEY, email text, age integer, country_code text
);
INSERT INTO {SOURCE_SCHEMA}.customers (email, age, country_code) VALUES
    ('a@x.pl', 30, 'PL'),
    ('a@x.pl', 40, 'DE'),
    ('a@x.pl', NULL, 'XX'),
    ('b@x.pl', 200, 'PL'),
    (NULL, -1, NULL),
    ('brak-malpy', 25, 'PL');
"""


@pytest.fixture(scope="session")
def source_database_url(test_database_url):
    """The test database doubles as a source database with a dedicated schema."""
    engine = create_engine(test_database_url)
    with engine.begin() as connection:
        connection.execute(text(f"DROP SCHEMA IF EXISTS {SOURCE_SCHEMA} CASCADE"))
        for statement in filter(str.strip, SOURCE_FIXTURE_SQL.split(";")):
            connection.execute(text(statement))
    yield test_database_url
    with engine.begin() as connection:
        connection.execute(text(f"DROP SCHEMA {SOURCE_SCHEMA} CASCADE"))
    engine.dispose()


class WebhookReceiver:
    """Local HTTP receiver on 127.0.0.1; each request is answered with the queued status."""

    def __init__(self):
        import http.server
        import threading

        self.requests: list[dict] = []
        self.status = 200
        self.headers: dict[str, str] = {}
        self.delay_seconds = 0.0
        receiver = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                import time

                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                receiver.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "body": body}
                )
                if receiver.delay_seconds:
                    time.sleep(receiver.delay_seconds)
                self.send_response(receiver.status)
                for name, value in receiver.headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    def url(self, path: str = "/hook") -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def webhook_receiver():
    receiver = WebhookReceiver()
    yield receiver
    receiver.close()


@pytest.fixture
def allow_private_webhooks(monkeypatch):
    """Development switch of the SSRF guard, as WEBHOOK_ALLOW_PRIVATE_TARGETS=true would set."""
    from config import get_settings

    monkeypatch.setattr(get_settings(), "webhook_allow_private_targets", True)


@pytest.fixture
def fake_dns(monkeypatch):
    """Maps host names to addresses for the SSRF checks; literal addresses resolve to themselves."""
    import ipaddress
    import socket

    import webhooks

    table: dict[str, list[str]] = {}

    def getaddrinfo(host, port, *args, **kwargs):
        try:
            ipaddress.ip_address(host)
            addresses = [host]
        except ValueError:
            if host not in table:
                raise socket.gaierror("unknown host") from None
            addresses = table[host]
        return [
            (
                socket.AF_INET6 if ":" in address else socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                (address, port),
            )
            for address in addresses
        ]

    monkeypatch.setattr(webhooks.socket, "getaddrinfo", getaddrinfo)
    return table
