"""Access to monitored source databases (ADR-015, ADR-016).

Every session is a read-only transaction with a statement_timeout and is rolled back on exit,
so even a CUSTOM_SQL statement cannot persist changes. This complements, but does not replace,
a database account with SELECT privileges only (see docs/source_readonly_role.sql).
"""

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from config import DEFAULT_POSTGRES_PORT, get_settings, split_host_port

logger = logging.getLogger(__name__)

SOURCE_DRIVERNAME = "postgresql+pg8000"
# Extra time for the client socket, so the server-side statement_timeout fires first.
SOCKET_TIMEOUT_MARGIN_SECONDS = 10


class UserFacingError(Exception):
    """An error whose message is already written in Polish for the user."""


class SourceDatabaseError(UserFacingError):
    pass


SOURCE_ERROR_PREFIX = "Błąd bazy źródłowej"
CONNECTION_ERROR_PREFIX = "Błąd połączenia z bazą źródłową"
CONNECTION_FAILED_MESSAGE = (
    f"{CONNECTION_ERROR_PREFIX}: nie można nawiązać połączenia "
    "(host niedostępny, zły port lub zapora)."
)
UNEXPECTED_ERROR_MESSAGE = "Nieoczekiwany błąd podczas komunikacji z bazą źródłową."

# Polish texts for SQLSTATE codes; "{name}" is the first quoted identifier of the server message
# (an object name chosen by the user, so it is safe to show untranslated).
SQLSTATE_MESSAGES = {
    "42P01": "tabela lub widok {name} nie istnieje albo konto nie ma do niego dostępu",
    "42703": "kolumna {name} nie istnieje",
    "42883": "funkcja lub operator {name} nie istnieje dla podanych typów",
    "42601": "błąd składni zapytania SQL",
    "42501": "konto połączenia nie ma uprawnień do obiektu {name}",
    "57014": "zapytanie przekroczyło limit czasu wykonania (statement_timeout) i zostało przerwane",
    "22P02": "nieprawidłowy format wartości (np. tekst w miejscu liczby)",
    "22012": "dzielenie przez zero",
    "2201B": "nieprawidłowe wyrażenie regularne",
    "25006": "zapytanie próbuje zmienić dane, a sesja bazy źródłowej jest tylko do odczytu",
    "0A000": "zapytanie używa konstrukcji niedozwolonej w tym miejscu",
    "28P01": "nieprawidłowy użytkownik lub hasło",
    "28000": "serwer odrzucił logowanie tego użytkownika",
    "3D000": "baza danych {name} nie istnieje",
}
# SQLSTATE classes caused by the source itself (connection, resources, server state); the rest
# describe the query, e.g. syntax errors or missing objects.
SOURCE_FAILURE_CLASSES = {"08", "28", "3D", "53", "54", "55", "57", "58", "XX"}
QUOTED_NAME = re.compile(r'"([^"]+)"')


def normalize_source_uri(uri: str) -> URL:
    url = make_url(uri)
    if url.get_backend_name() != "postgresql":
        raise SourceDatabaseError("Obsługiwane są wyłącznie bazy PostgreSQL (postgresql://...).")
    # Only pg8000 is installed (ADR-002); postgresql:// and other driver suffixes are rewritten.
    url = url.set(drivername=SOURCE_DRIVERNAME)
    # Inside containers an address saved for the host points at the container itself, so it is
    # rewritten to the service name; the stored, encrypted URI stays unchanged (ADR-049).
    host_map = get_settings().source_host_map
    target = host_map.get(f"{(url.host or '').lower()}:{url.port or DEFAULT_POSTGRES_PORT}")
    if target:
        host, port = split_host_port(target)
        url = url.set(host=host, port=port)
    return url


def server_error_fields(error: Exception) -> dict | None:
    if isinstance(error, DBAPIError) and error.orig is not None and error.orig.args:
        details = error.orig.args[0]
        # pg8000 passes the server error fields as a dict: "C" is the SQLSTATE, "M" the message.
        if isinstance(details, dict):
            return details
    return None


def sqlstate(error: Exception) -> str | None:
    fields = server_error_fields(error)
    return fields.get("C") if fields else None


def is_query_error(error: Exception) -> bool:
    """True when the source rejected the query itself, not when the source failed."""
    code = sqlstate(error)
    if code is None or code == "57014":
        return False
    return code[:2] not in SOURCE_FAILURE_CLASSES


def error_reason(code: str, server_message: str) -> str:
    """Polish reason without the prefix and the final period, e.g. for nesting in a sentence."""
    template = SQLSTATE_MESSAGES.get(code)
    if template is None:
        return f"{SOURCE_ERROR_PREFIX.lower()} (SQLSTATE {code})"
    found = QUOTED_NAME.search(server_message)
    name = f"„{found.group(1)}”" if found else ""
    description = " ".join(template.format(name=name).split())
    return f"{description} (SQLSTATE {code})"


def translate_server_error(code: str, server_message: str) -> str:
    if code not in SQLSTATE_MESSAGES:
        if code.startswith("08"):
            return f"{CONNECTION_ERROR_PREFIX}: połączenie zostało przerwane (SQLSTATE {code})."
        return f"{SOURCE_ERROR_PREFIX} (SQLSTATE {code})."
    return f"{SOURCE_ERROR_PREFIX}: {error_reason(code, server_message)}."


def query_error_reason(error: Exception) -> str:
    """Reason of a query error rejected by the server; the raw server text goes only to the log."""
    fields = server_error_fields(error) or {}
    code = str(fields.get("C", ""))
    logger.warning("Source database error %s: %s", code, fields.get("M"))
    return error_reason(code, str(fields.get("M", "")))


def describe_error(error: Exception) -> str:
    """Polish message for the user; the raw server text goes only to the log."""
    if isinstance(error, UserFacingError):
        return str(error)
    fields = server_error_fields(error)
    if fields is not None:
        code = str(fields.get("C", ""))
        logger.warning("Source database error %s: %s", code, fields.get("M"))
        if code:
            return translate_server_error(code, str(fields.get("M", "")))
        return f"{SOURCE_ERROR_PREFIX}."
    if isinstance(error, DBAPIError):
        # Without server fields the driver could not reach the server at all.
        logger.warning("Source connection error: %s", error.orig)
        return CONNECTION_FAILED_MESSAGE
    logger.error("Unexpected source error", exc_info=error)
    return UNEXPECTED_ERROR_MESSAGE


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
