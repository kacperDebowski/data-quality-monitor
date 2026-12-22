"""Rule engine: one Strategy class per check type (ADR-012, ADR-015).

Queries are built with SQLAlchemy Core: identifiers are verified against the source schema and
quoted by the dialect, and user-provided values (regex patterns, range bounds) are sent as bound
parameters, never formatted into SQL. Execution happens in a read-only session (source_db).
"""

import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sqlalchemy import Text, column, exists, func, not_, or_, select, table, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, StatementError
from sqlalchemy.sql import ColumnElement, Executable, TableClause

from introspection import TableName, verify_rule_identifiers
from models import CheckType, ExecutionStatus, RuleType, ValidationRule
from source_db import (
    UserFacingError,
    is_query_error,
    query_error_reason,
    source_session,
    sqlstate,
)


class RuleExecutionError(UserFacingError):
    pass


class RuleDefinitionError(UserFacingError):
    """The check a new rule defines cannot run on its source (reported as 422)."""


@dataclass(frozen=True)
class CheckResult:
    anomaly_count: int
    rows_scanned: int
    duration_ms: int

    @property
    def anomaly_ratio(self) -> float:
        # An empty table has no anomalies; the ratio is defined as 0 rather than undefined.
        return self.anomaly_count / self.rows_scanned if self.rows_scanned else 0.0


def evaluate_status(anomaly_ratio: float, max_anomaly_ratio: float) -> ExecutionStatus:
    if anomaly_ratio <= max_anomaly_ratio:
        return ExecutionStatus.SUCCESS
    return ExecutionStatus.FAILED


def source_table(qualified_name: str, *column_names: str) -> TableClause:
    # Always schema-qualified, so the query hits the same table the whitelist check resolved.
    name = TableName.parse(qualified_name)
    return table(name.name, *(column(c) for c in column_names), schema=name.schema)


def to_count(value: object, source: str) -> int:
    if value is None:
        raise RuleExecutionError(f"Zapytanie {source} nie zwróciło wartości.")
    try:
        count = int(value)
    except (TypeError, ValueError):
        raise RuleExecutionError(
            f"Zapytanie {source} musi zwracać liczbę całkowitą, zwróciło: {value!r}."
        ) from None
    if count < 0:
        raise RuleExecutionError(f"Zapytanie {source} zwróciło liczbę ujemną: {count}.")
    return count


class CheckStrategy(ABC):
    def count_anomalies(self, connection: Connection, rule: ValidationRule) -> int:
        return to_count(connection.execute(self.anomaly_query(rule)).scalar(), "anomalii")

    def count_rows(self, connection: Connection, rule: ValidationRule) -> int:
        query = select(func.count()).select_from(source_table(rule.target_table))
        return to_count(connection.execute(query).scalar(), "liczby rekordów")

    @abstractmethod
    def anomaly_query(self, rule: ValidationRule) -> Executable: ...


class ColumnCheckStrategy(CheckStrategy):
    def anomaly_query(self, rule: ValidationRule) -> Executable:
        target = source_table(rule.target_table, rule.target_column)
        condition = self.anomaly_condition(target.c[rule.target_column], rule.parameters or {})
        return select(func.count()).select_from(target).where(condition)

    @abstractmethod
    def anomaly_condition(self, value: ColumnElement, parameters: dict) -> ColumnElement: ...


class NullCheckStrategy(ColumnCheckStrategy):
    def anomaly_condition(self, value: ColumnElement, parameters: dict) -> ColumnElement:
        return value.is_(None)


class DuplicateStrategy(CheckStrategy):
    """Counts redundant copies: a value present 3 times yields 2 anomalies. NULLs are skipped."""

    def anomaly_query(self, rule: ValidationRule) -> Executable:
        target = source_table(rule.target_table, rule.target_column)
        value = target.c[rule.target_column]
        return select(func.count(value) - func.count(value.distinct())).select_from(target)


class RegexStrategy(ColumnCheckStrategy):
    def anomaly_condition(self, value: ColumnElement, parameters: dict) -> ColumnElement:
        # The cast lets the check run on non-text columns; NULLs belong to NULL_CHECK.
        matches = value.cast(Text).regexp_match(parameters["pattern"])
        return value.is_not(None) & not_(matches)


class RangeStrategy(ColumnCheckStrategy):
    def anomaly_condition(self, value: ColumnElement, parameters: dict) -> ColumnElement:
        out_of_range = []
        if parameters.get("min") is not None:
            out_of_range.append(value < parameters["min"])
        if parameters.get("max") is not None:
            out_of_range.append(value > parameters["max"])
        return value.is_not(None) & or_(*out_of_range)


class ForeignKeyStrategy(CheckStrategy):
    def anomaly_query(self, rule: ValidationRule) -> Executable:
        target = source_table(rule.target_table, rule.target_column)
        ref_column = rule.parameters["ref_column"]
        # Aliased, so a rule referencing its own table produces a correlated subquery.
        reference = source_table(rule.parameters["ref_table"], ref_column).alias("ref")
        value = target.c[rule.target_column]
        has_match = exists().where(reference.c[ref_column] == value)
        return select(func.count()).select_from(target).where(value.is_not(None) & ~has_match)


def bind_parameter_message(field_name: str) -> str:
    return (
        f"Zapytanie {field_name} zawiera dwukropek bezpośrednio przed nazwą (np. „:true”), "
        "który jest traktowany jako parametr zapytania. Zapisz go jako „\\:” albo oddziel go "
        "spacją od nazwy."
    )


def scalar_count(connection: Connection, query: Executable, field_name: str) -> int:
    try:
        value = connection.execute(query).scalar()
    except DBAPIError:
        raise
    except StatementError:
        # text() reads ":name" as a bind parameter, so the query fails before reaching the server.
        raise RuleExecutionError(bind_parameter_message(field_name)) from None
    return to_count(value, field_name)


class CustomSqlStrategy(CheckStrategy):
    def anomaly_query(self, rule: ValidationRule) -> Executable:
        return text(rule.custom_sql)

    def count_anomalies(self, connection: Connection, rule: ValidationRule) -> int:
        return scalar_count(connection, self.anomaly_query(rule), "custom_sql")

    def count_rows(self, connection: Connection, rule: ValidationRule) -> int:
        if rule.total_sql:
            return scalar_count(connection, text(rule.total_sql), "total_sql")
        return super().count_rows(connection, rule)


STRATEGIES: dict[CheckType, CheckStrategy] = {
    CheckType.NULL_CHECK: NullCheckStrategy(),
    CheckType.DUPLICATE: DuplicateStrategy(),
    CheckType.REGEX: RegexStrategy(),
    CheckType.RANGE: RangeStrategy(),
    CheckType.FOREIGN_KEY: ForeignKeyStrategy(),
}
CUSTOM_SQL_STRATEGY = CustomSqlStrategy()


def get_strategy(rule: ValidationRule) -> CheckStrategy:
    if rule.rule_type == RuleType.CUSTOM_SQL:
        return CUSTOM_SQL_STRATEGY
    if rule.check_type not in STRATEGIES:
        raise RuleExecutionError("Reguła BUILT_IN wymaga podania typu kontroli (check_type).")
    if not rule.target_column:
        raise RuleExecutionError(
            "Reguła BUILT_IN wymaga podania kolumny docelowej (target_column)."
        )
    return STRATEGIES[rule.check_type]


def run_rule(
    connection_uri: str, rule: ValidationRule, statement_timeout_seconds: int | None = None
) -> CheckResult:
    strategy = get_strategy(rule)
    with source_session(connection_uri, statement_timeout_seconds) as connection:
        verify_rule_identifiers(connection, rule)
        started = time.perf_counter()
        anomaly_count = strategy.count_anomalies(connection, rule)
        rows_scanned = strategy.count_rows(connection, rule)
        duration_ms = round((time.perf_counter() - started) * 1000)

    # A ratio above 1 would push the rule score below 0 (ADR-012), so it is reported as an error.
    if anomaly_count > rows_scanned:
        raise RuleExecutionError(
            f"Liczba anomalii ({anomaly_count}) przekracza liczbę przeskanowanych rekordów "
            f"({rows_scanned}). Sprawdź zapytania custom_sql i total_sql."
        )
    return CheckResult(anomaly_count, rows_scanned, duration_ms)


# --- Validation of a new rule's definition (ADR-047) ---

LEADING_COMMENTS = re.compile(r"(?:\s+|--[^\n]*|/\*.*?\*/)*", re.DOTALL)
FIRST_WORD = re.compile(r"[A-Za-z]+")
READ_KEYWORDS = {"select", "with"}


def first_keyword(sql: str) -> str:
    rest = sql[LEADING_COMMENTS.match(sql).end() :]
    found = FIRST_WORD.match(rest)
    return found.group(0).lower() if found else ""


def without_trailing_semicolons(sql: str) -> str:
    sql = sql.strip()
    while sql.endswith(";"):
        sql = sql[:-1].rstrip()
    return sql


def validate_pattern(connection: Connection, pattern: str) -> None:
    try:
        with connection.begin_nested():
            connection.execute(text("SELECT '' ~ :pattern"), {"pattern": pattern})
    except DBAPIError as error:
        if sqlstate(error) != "2201B":
            raise
        raise RuleDefinitionError(
            "Wzorzec nie jest poprawnym wyrażeniem regularnym PostgreSQL (SQLSTATE 2201B)."
        ) from None


def validate_read_query(connection: Connection, sql: str, field_name: str) -> None:
    """Plans the query without running it; only a single read-only SELECT or WITH passes.

    The query is planned as a subquery: PostgreSQL rejects there a data-modifying WITH, SELECT
    INTO, other statement types and several statements, so writing queries fail at planning.
    EXPLAIN without ANALYZE does not execute the query.
    """
    if first_keyword(sql) not in READ_KEYWORDS:
        raise RuleDefinitionError(
            f"Zapytanie {field_name} musi być pojedynczą instrukcją SELECT lub WITH."
        )
    # The newline keeps a trailing "--" comment from swallowing the closing parenthesis.
    explain = f"EXPLAIN SELECT 1 FROM ({without_trailing_semicolons(sql)}\n) AS {field_name}_check"
    try:
        with connection.begin_nested():
            connection.execute(text(explain))
    except DBAPIError as error:
        if not is_query_error(error):
            raise
        if sqlstate(error) == "0A000":
            reason = (
                "zapytanie może tylko odczytywać dane i nie może zawierać instrukcji "
                "zmieniających dane w klauzuli WITH (SQLSTATE 0A000)"
            )
        else:
            reason = query_error_reason(error)
        raise RuleDefinitionError(f"Zapytanie {field_name} jest nieprawidłowe: {reason}.") from None
    except StatementError:
        raise RuleDefinitionError(bind_parameter_message(field_name)) from None


def validate_rule_definition(connection: Connection, rule) -> None:
    """Checks a new rule's pattern or SQL on its source; accepts the ORM model or the API schema."""
    if rule.rule_type == RuleType.CUSTOM_SQL:
        validate_read_query(connection, rule.custom_sql, "custom_sql")
        if rule.total_sql:
            validate_read_query(connection, rule.total_sql, "total_sql")
    elif rule.check_type == CheckType.REGEX:
        validate_pattern(connection, rule.parameters["pattern"])
