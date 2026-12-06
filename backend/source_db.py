"""Access to monitored source databases (ADR-015, ADR-016).

Every session is a read-only transaction with a statement_timeout and is rolled back on exit,
so even a CUSTOM_SQL statement cannot persist changes. This complements, but does not replace,
a database account with SELECT privileges only (see docs/source_readonly_role.sql).
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from config import get_settings

SOURCE_DRIVERNAME = "postgresql+pg8000"
# Extra time for the client socket, so the server-side statement_timeout fires first.
SOCKET_TIMEOUT_MARGIN_SECONDS = 10


class SourceDatabaseError(Exception):
    pass


def normalize_source_uri(uri: str) -> URL:
    url = make_url(uri)
    if url.get_backend_name() != "postgresql":
        raise SourceDatabaseError("Obsługiwane są wyłącznie bazy PostgreSQL (postgresql://...).")
    # Only pg8000 is installed (ADR-002); postgresql:// and other driver suffixes are rewritten.
    return url.set(drivername=SOURCE_DRIVERNAME)


def describe_error(error: Exception) -> str:
    if isinstance(error, DBAPIError):
        details = error.orig.args[0] if error.orig is not None and error.orig.args else None
        # pg8000 passes the server error fields as a dict; "M" is the primary message.
        if isinstance(details, dict) and "M" in details:
            return f"Błąd bazy źródłowej: {details['M']}"
        return f"Błąd połączenia z bazą źródłową: {error.orig}"
    return str(error)


@contextmanager
def source_session(
    connection_uri: str, statement_timeout_seconds: int | None = None
) -> Iterator[Connection]:
    timeout = statement_timeout_seconds or get_settings().source_statement_timeout_seconds
    engine = create_engine(
        normalize_source_uri(connection_uri),
        poolclass=NullPool,
        connect_args={"timeout": timeout + SOCKET_TIMEOUT_MARGIN_SECONDS},
    )
    try:
        with engine.connect() as connection:
            # Must be the first statement of the transaction; the following SELECT takes a
            # snapshot, after which the transaction can no longer be switched to read-write.
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(
                text("SELECT set_config('statement_timeout', :timeout, true)"),
                {"timeout": f"{timeout}s"},
            )
            yield connection
            connection.rollback()
    finally:
        engine.dispose()
