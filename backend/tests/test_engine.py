import pytest
from sqlalchemy.dialects import postgresql

from engine import (
    CheckResult,
    RuleExecutionError,
    describe_error,
    evaluate_status,
    get_strategy,
    normalize_source_uri,
    run_rule,
)
from models import CheckType, ExecutionStatus, QualityDimension, RuleType, ValidationRule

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


def test_missing_table_is_reported_in_polish(source_database_url):
    rule = built_in_rule(CheckType.NULL_CHECK, table="dq_source.missing")

    with pytest.raises(Exception) as error:
        run_rule(source_database_url, rule)

    message = describe_error(error.value)
    assert message.startswith("Błąd bazy źródłowej:")
    assert "missing" in message
    assert "[SQL:" not in message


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


def test_non_postgresql_uri_is_rejected():
    with pytest.raises(RuleExecutionError, match="PostgreSQL"):
        normalize_source_uri("mysql://u:p@127.0.0.1/db")


def test_anomaly_ratio_and_status_threshold():
    result = CheckResult(anomaly_count=1, rows_scanned=4, duration_ms=1)

    assert result.anomaly_ratio == 0.25
    assert evaluate_status(0.25, 0.25) == ExecutionStatus.SUCCESS
    assert evaluate_status(0.25, 0.2) == ExecutionStatus.FAILED
    assert CheckResult(0, 0, 0).anomaly_ratio == 0.0
