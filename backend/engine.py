"""Rule engine: one Strategy class per check type (ADR-012, ADR-015).

Queries are built with SQLAlchemy Core: identifiers are quoted by the dialect and user-provided
values (regex patterns, range bounds) are sent as bound parameters, never formatted into SQL.
"""

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sqlalchemy import Text, column, create_engine, exists, func, not_, or_, select, table, text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import ColumnElement, Executable, TableClause

from models import CheckType, ExecutionStatus, RuleType, ValidationRule

SOURCE_DRIVERNAME = "postgresql+pg8000"


class RuleExecutionError(Exception):
    pass


@dataclass(frozen=True)
class CheckResult:
    anomaly_count: int
    rows_scanned: int
    duration_ms: int

    @property
    def anomaly_ratio(self) -> float:
        # An empty table has no anomalies; the ratio is defined as 0 rather than undefined.
        return self.anomaly_count / self.rows_scanned if self.rows_scanned else 0.0


def normalize_source_uri(uri: str) -> URL:
    url = make_url(uri)
    if url.get_backend_name() != "postgresql":
        raise RuleExecutionError("Obsługiwane są wyłącznie bazy PostgreSQL (postgresql://...).")
    # Only pg8000 is installed (ADR-002); postgresql:// and other driver suffixes are rewritten.
    return url.set(drivername=SOURCE_DRIVERNAME)


def evaluate_status(anomaly_ratio: float, max_anomaly_ratio: float) -> ExecutionStatus:
    if anomaly_ratio <= max_anomaly_ratio:
        return ExecutionStatus.SUCCESS
    return ExecutionStatus.FAILED


def describe_error(error: Exception) -> str:
    if isinstance(error, DBAPIError):
        details = error.orig.args[0] if error.orig is not None and error.orig.args else None
        # pg8000 passes the server error fields as a dict; "M" is the primary message.
        if isinstance(details, dict) and "M" in details:
            return f"Błąd bazy źródłowej: {details['M']}"
        return f"Błąd połączenia z bazą źródłową: {error.orig}"
    return str(error)


def source_table(qualified_name: str, *column_names: str) -> TableClause:
    schema, _, name = qualified_name.rpartition(".")
    return table(name, *(column(c) for c in column_names), schema=schema or None)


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


class CustomSqlStrategy(CheckStrategy):
    def anomaly_query(self, rule: ValidationRule) -> Executable:
        return text(rule.custom_sql)

    def count_anomalies(self, connection: Connection, rule: ValidationRule) -> int:
        return to_count(connection.execute(self.anomaly_query(rule)).scalar(), "custom_sql")

    def count_rows(self, connection: Connection, rule: ValidationRule) -> int:
        if rule.total_sql:
            return to_count(connection.execute(text(rule.total_sql)).scalar(), "total_sql")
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


def run_rule(connection_uri: str, rule: ValidationRule) -> CheckResult:
    strategy = get_strategy(rule)
    # NullPool: each run opens one short-lived connection instead of a pool per source.
    source_engine = create_engine(normalize_source_uri(connection_uri), poolclass=NullPool)
    try:
        with source_engine.connect() as connection:
            started = time.perf_counter()
            anomaly_count = strategy.count_anomalies(connection, rule)
            rows_scanned = strategy.count_rows(connection, rule)
            duration_ms = round((time.perf_counter() - started) * 1000)
    finally:
        source_engine.dispose()

    # A ratio above 1 would push the rule score below 0 (ADR-012), so it is reported as an error.
    if anomaly_count > rows_scanned:
        raise RuleExecutionError(
            f"Liczba anomalii ({anomaly_count}) przekracza liczbę przeskanowanych rekordów "
            f"({rows_scanned}). Sprawdź zapytania custom_sql i total_sql."
        )
    return CheckResult(anomaly_count, rows_scanned, duration_ms)
