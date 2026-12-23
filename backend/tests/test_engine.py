import pytest
from sqlalchemy.dialects import postgresql

from config import get_settings
from engine import (
    CheckResult,
    RuleExecutionError,
    evaluate_status,
    get_strategy,
    run_rule,
)
from introspection import IdentifierError, TableName
from models import CheckType, ExecutionStatus, QualityDimension, RuleType, ValidationRule
from source_db import (
    CONNECTION_FAILED_MESSAGE,
    SourceDatabaseError,
    describe_error,
    normalize_source_uri,
    translate_server_error,
)

CUSTOMERS = "dq_source.customers"


def built_in_rule(check_type, column="email", parameters=None, table=CUSTOMERS):
    return ValidationRule(
        rule_type=RuleType.BUILT_IN,
        check_type=check_type,
        dimension=QualityDimension.COMPLETENESS,
        target_table=table,
        target_column=column,
        parameters=parameters or {},
    )


def custom_sql_rule(custom_sql, total_sql=None):
    return ValidationRule(
        rule_type=RuleType.CUSTOM_SQL,
        dimension=QualityDimension.CONSISTENCY,
        target_table=CUSTOMERS,
        custom_sql=custom_sql,
        total_sql=total_sql,
    )


@pytest.mark.parametrize(
    ("rule", "expected_anomalies"),
    [
        (built_in_rule(CheckType.NULL_CHECK), 1),
        (built_in_rule(CheckType.DUPLICATE), 2),
        (built_in_rule(CheckType.REGEX, parameters={"pattern": "^[^@]+@[^@]+$"}), 1),
        (built_in_rule(CheckType.RANGE, "age", {"min": 0, "max": 150}), 2),
        (built_in_rule(CheckType.RANGE, "age", {"min": 18, "max": None}), 1),
        (built_in_rule(CheckType.RANGE, "age", {"min": None, "max": 100}), 1),
        (
            built_in_rule(
                CheckType.FOREIGN_KEY,
                "country_code",
                {"ref_table": "dq_source.countries", "ref_column": "code"},
            ),
            1,
        ),
        (
            built_in_rule(
                CheckType.FOREIGN_KEY, "email", {"ref_table": CUSTOMERS, "ref_column": "email"}
            ),
            0,
        ),
        (custom_sql_rule("SELECT COUNT(*) FROM dq_source.customers WHERE age > 100"), 1),
    ],
    ids=[
        "null",
        "duplicate",
        "regex",
        "range",
        "range-min-only",
        "range-max-only",
        "foreign-key",
        "foreign-key-self",
        "custom-sql",
    ],
)
def test_strategies_count_known_defects(source_database_url, rule, expected_anomalies):
    result = run_rule(source_database_url, rule)

    assert result.anomaly_count == expected_anomalies
    assert result.rows_scanned == 6
    assert result.duration_ms >= 0


def test_custom_sql_total_sql_overrides_denominator(source_database_url):
    rule = custom_sql_rule(
        "SELECT COUNT(*) FROM dq_source.customers WHERE age > 100",
        total_sql="SELECT COUNT(*) FROM dq_source.customers WHERE age IS NOT NULL",
    )

    result = run_rule(source_database_url, rule)

    assert (result.anomaly_count, result.rows_scanned) == (1, 5)


def test_regex_pattern_is_bound_parameter(source_database_url):
    pattern = "^[^']*$'; DROP TABLE dq_source.customers; --"
    rule = built_in_rule(CheckType.REGEX, parameters={"pattern": pattern})

    query = get_strategy(rule).anomaly_query(rule).compile(dialect=postgresql.dialect())

    assert pattern not in str(query)
    assert pattern in query.params.values()
    assert run_rule(source_database_url, rule).anomaly_count == 5


def test_identifiers_are_quoted_not_injected():
    rule = built_in_rule(CheckType.NULL_CHECK, column='email" IS NULL OR 1=1 --')

    sql = str(get_strategy(rule).anomaly_query(rule).compile(dialect=postgresql.dialect()))

    assert '"email"" IS NULL OR 1=1 --"' in sql


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        (built_in_rule(CheckType.NULL_CHECK, table="dq_source.missing"), "Tabela dq_source"),
        (built_in_rule(CheckType.NULL_CHECK, column="missing"), "Kolumna missing"),
        (built_in_rule(CheckType.RANGE, parameters={"min": 0}), "wymaga kolumny liczbowej"),
        (
            built_in_rule(
                CheckType.FOREIGN_KEY,
                "country_code",
                {"ref_table": "dq_source.countries", "ref_column": "missing"},
            ),
            "Kolumna missing",
        ),
    ],
    ids=["table", "column", "range-type", "reference-column"],
)
def test_identifiers_are_checked_before_query(source_database_url, rule, message):
    # Rules may outlive schema changes in the source, so the engine checks again at run time.
    with pytest.raises(IdentifierError, match=message):
        run_rule(source_database_url, rule)


def test_source_sql_error_is_reported_without_sqlalchemy_dump(source_database_url):
    rule = custom_sql_rule("SELECT COUNT(*) FROM dq_source.missing")

    with pytest.raises(Exception) as error:
        run_rule(source_database_url, rule)

    message = describe_error(error.value)
    assert message == (
        "Błąd bazy źródłowej: tabela lub widok „dq_source.missing” nie istnieje albo konto nie ma "
        "do niego dostępu (SQLSTATE 42P01)."
    )
    assert "[SQL:" not in message


@pytest.mark.parametrize(
    "custom_sql",
    [
        "WITH removed AS (DELETE FROM dq_source.countries RETURNING 1) "
        "SELECT COUNT(*) FROM removed",
        "SELECT 0; DELETE FROM dq_source.countries",
        "SET TRANSACTION READ WRITE",
    ],
    ids=["writing-cte", "multiple-statements", "switch-to-read-write"],
)
def test_custom_sql_cannot_modify_source(source_database_url, custom_sql):
    with pytest.raises(Exception) as error:
        run_rule(source_database_url, custom_sql_rule(custom_sql))

    assert "Błąd bazy źródłowej" in describe_error(error.value)
    count_rule = custom_sql_rule("SELECT COUNT(*) FROM dq_source.countries")
    assert run_rule(source_database_url, count_rule).anomaly_count == 2


def test_statement_timeout_stops_long_query(source_database_url):
    rule = custom_sql_rule("SELECT COUNT(*) FROM pg_sleep(3)")

    with pytest.raises(Exception) as error:
        run_rule(source_database_url, rule, statement_timeout_seconds=1)

    assert describe_error(error.value) == (
        "Błąd bazy źródłowej: zapytanie przekroczyło limit czasu wykonania (statement_timeout) "
        "i zostało przerwane (SQLSTATE 57014)."
    )


@pytest.mark.parametrize(
    ("code", "server_message", "expected"),
    [
        ("42703", 'column "agee" does not exist', "kolumna „agee” nie istnieje (SQLSTATE 42703)."),
        ("42601", 'syntax error at or near "FROM"', "błąd składni zapytania SQL (SQLSTATE 42601)."),
        ("22P02", 'invalid input syntax for type integer: "x"', "nieprawidłowy format wartości"),
        ("2201B", "invalid regular expression: brackets [] not balanced", "wyrażenie regularne"),
        ("42501", 'permission denied for table "orders"', "uprawnień do obiektu „orders”"),
        ("28P01", 'password authentication failed for user "reader"', "nieprawidłowy użytkownik"),
        ("3D000", 'database "shop" does not exist', "baza danych „shop” nie istnieje"),
    ],
)
def test_server_errors_are_translated_to_polish(code, server_message, expected):
    message = translate_server_error(code, server_message)

    assert message.startswith("Błąd bazy źródłowej: ")
    assert expected in message
    assert server_message not in message


def test_unknown_codes_fall_back_to_a_polish_message_with_the_code():
    assert translate_server_error("XX000", "internal error") == (
        "Błąd bazy źródłowej (SQLSTATE XX000)."
    )
    assert translate_server_error("08006", "connection failure").startswith(
        "Błąd połączenia z bazą źródłową: połączenie zostało przerwane"
    )


def test_unreachable_host_gets_a_polish_message():
    with pytest.raises(Exception) as error:
        run_rule("postgresql://u:p@127.0.0.1:1/db", custom_sql_rule("SELECT 0"))

    assert describe_error(error.value) == CONNECTION_FAILED_MESSAGE


def test_own_errors_keep_their_messages_and_others_are_hidden():
    assert describe_error(RuleExecutionError("Komunikat.")) == "Komunikat."
    assert describe_error(KeyError("pattern")) == (
        "Nieoczekiwany błąd podczas komunikacji z bazą źródłową."
    )


def test_unqualified_table_name_resolves_to_public_schema():
    assert TableName.parse("customers") == TableName("public", "customers")
    assert TableName.parse("dq_source.customers").qualified == "dq_source.customers"


@pytest.mark.parametrize(
    ("custom_sql", "message"),
    [
        ("SELECT NULL", "nie zwróciło wartości"),
        ("SELECT 'abc'", "musi zwracać liczbę całkowitą"),
        ("SELECT -1", "liczbę ujemną"),
        ("SELECT 100", "przekracza liczbę przeskanowanych rekordów"),
    ],
)
def test_invalid_custom_sql_results_are_rejected(source_database_url, custom_sql, message):
    with pytest.raises(RuleExecutionError, match=message):
        run_rule(source_database_url, custom_sql_rule(custom_sql))


def test_built_in_rule_without_column_is_rejected():
    with pytest.raises(RuleExecutionError, match="target_column"):
        get_strategy(built_in_rule(CheckType.NULL_CHECK, column=None))


@pytest.mark.parametrize(
    "uri",
    [
        "postgresql://u:p@127.0.0.1:5433/db",
        "postgresql+psycopg2://u:p@127.0.0.1:5433/db",
        "postgresql+pg8000://u:p@127.0.0.1:5433/db",
    ],
)
def test_source_uri_is_normalized_to_pg8000(uri):
    url = normalize_source_uri(uri)

    assert url.drivername == "postgresql+pg8000"
    assert (url.username, url.password, url.port, url.database) == ("u", "p", 5433, "db")


@pytest.mark.parametrize(
    ("uri", "expected"),
    [
        ("postgresql://u:p@127.0.0.1:5433/db", ("postgres", 5432)),
        ("postgresql://u:p@LOCALHOST:5433/db", ("postgres", 5432)),
        ("postgresql://u:p@source-host/db", ("replica", 6432)),
        ("postgresql://u:p@127.0.0.1:5434/db", ("127.0.0.1", 5434)),
        ("postgresql://u:p@db.example.com:5433/db", ("db.example.com", 5433)),
    ],
    ids=["mapped", "host-case", "default-port", "other-port", "other-host"],
)
def test_source_host_map_rewrites_only_matching_addresses(monkeypatch, uri, expected):
    """ADR-049: containers reach sources saved as 127.0.0.1:5433 under the service name."""
    monkeypatch.setattr(
        get_settings(),
        "source_host_map",
        {
            "127.0.0.1:5433": "postgres:5432",
            "localhost:5433": "postgres:5432",
            "source-host:5432": "replica:6432",
        },
    )

    url = normalize_source_uri(uri)

    assert (url.host, url.port) == expected
    assert (url.drivername, url.username, url.password, url.database) == (
        "postgresql+pg8000",
        "u",
        "p",
        "db",
    )


def test_non_postgresql_uri_is_rejected():
    with pytest.raises(SourceDatabaseError, match="PostgreSQL"):
        normalize_source_uri("mysql://u:p@127.0.0.1/db")


def test_anomaly_ratio_and_status_threshold():
    result = CheckResult(anomaly_count=1, rows_scanned=4, duration_ms=1)

    assert result.anomaly_ratio == 0.25
    assert evaluate_status(0.25, 0.25) == ExecutionStatus.SUCCESS
    assert evaluate_status(0.25, 0.2) == ExecutionStatus.FAILED
    assert CheckResult(0, 0, 0).anomaly_ratio == 0.0
