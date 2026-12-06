"""Column profiling of source tables (ADR-008, ADR-038).

Like the rule engine, queries are built with SQLAlchemy Core from identifiers verified against
the source schema, and run in a read-only session with statement_timeout (ADR-016).
"""

import time
from dataclasses import dataclass, field

from sqlalchemy import Text, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.sql import ColumnElement

from engine import source_table
from introspection import NUMERIC_TYPES, SourceTable, verify_profiling_target
from source_db import source_session

TOP_VALUES = 10
# Long values (e.g. free text) are cut, so one profile cannot grow without bounds.
MAX_VALUE_LENGTH = 200

# Types with an ordering in PostgreSQL; min/max are skipped for the rest (e.g. boolean, json).
ORDERED_TYPES = NUMERIC_TYPES | {
    "text",
    "character varying",
    "character",
    "date",
    "time without time zone",
    "time with time zone",
    "timestamp without time zone",
    "timestamp with time zone",
    "interval",
    "uuid",
}
# Types without an equality operator; they are compared as text for DISTINCT and GROUP BY.
TEXT_COMPARED_TYPES = {"json", "xml", "point", "line", "lseg", "box", "path", "polygon", "circle"}


@dataclass(frozen=True)
class ColumnProfile:
    target_table: str
    target_column: str
    row_count: int
    null_count: int
    distinct_count: int
    min_value: str | None
    max_value: str | None
    value_distribution: list[dict] = field(default_factory=list)
    duration_ms: int = 0


def shorten(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= MAX_VALUE_LENGTH else text[: MAX_VALUE_LENGTH - 1] + "…"


def profile_column(
    connection: Connection, table: SourceTable, column_name: str, row_count: int
) -> ColumnProfile:
    started = time.perf_counter()
    qualified = f"{table.schema}.{table.name}"
    data_type = table.columns[column_name]
    target = source_table(qualified, column_name)
    value: ColumnElement = target.c[column_name]
    comparable = value.cast(Text) if data_type in TEXT_COMPARED_TYPES else value

    aggregates = [func.count(value), func.count(comparable.distinct())]
    if data_type in ORDERED_TYPES:
        aggregates += [func.min(value).cast(Text), func.max(value).cast(Text)]
    stats = connection.execute(select(*aggregates).select_from(target)).one()
    non_null, distinct = stats[0], stats[1]
    min_value, max_value = (stats[2], stats[3]) if len(stats) > 2 else (None, None)

    frequency = func.count().label("count")
    as_text = comparable.cast(Text)
    top = connection.execute(
        select(as_text, frequency)
        .select_from(target)
        .where(value.is_not(None))
        .group_by(comparable)
        .order_by(frequency.desc(), as_text)
        .limit(TOP_VALUES)
    ).all()

    return ColumnProfile(
        target_table=qualified,
        target_column=column_name,
        row_count=row_count,
        null_count=row_count - non_null,
        distinct_count=distinct,
        min_value=shorten(min_value),
        max_value=shorten(max_value),
        value_distribution=[{"value": shorten(text), "count": count} for text, count in top],
        duration_ms=round((time.perf_counter() - started) * 1000),
    )


def profile_table(
    connection_uri: str,
    table: str,
    column: str | None = None,
    statement_timeout_seconds: int | None = None,
) -> list[ColumnProfile]:
    """Profiles every column of the table, or only the given one, in source column order."""
    with source_session(connection_uri, statement_timeout_seconds) as connection:
        target = verify_profiling_target(connection, table, column)
        qualified = f"{target.schema}.{target.name}"
        row_count = connection.execute(
            select(func.count()).select_from(source_table(qualified))
        ).scalar_one()
        return [profile_column(connection, target, name, row_count) for name in target.columns]
