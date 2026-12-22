"""Source schema introspection and the identifier whitelist for rules (ADR-016).

information_schema lists only objects the connected account may access, so the whitelist is
also the set of tables and columns the read-only account can read.
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from models import CheckType, RuleType
from source_db import UserFacingError

# Unqualified table names resolve to this schema, matching PostgreSQL's default search_path.
DEFAULT_SCHEMA = "public"
NUMERIC_TYPES = {"smallint", "integer", "bigint", "numeric", "real", "double precision"}
TABLE_TYPES = {"BASE TABLE": "table", "VIEW": "view", "FOREIGN": "foreign_table"}

COLUMNS_QUERY = """
SELECT c.table_schema, c.table_name, t.table_type, c.column_name, c.data_type
FROM information_schema.columns AS c
JOIN information_schema.tables AS t
  ON t.table_schema = c.table_schema AND t.table_name = c.table_name
WHERE c.table_schema NOT IN ('pg_catalog', 'information_schema')
  AND c.table_schema NOT LIKE 'pg\\_%'
  {table_filter}
ORDER BY c.table_schema, c.table_name, c.ordinal_position
"""
TABLE_FILTER = "AND c.table_schema = :schema AND c.table_name = :name"


class IdentifierError(UserFacingError):
    pass


@dataclass(frozen=True)
class TableName:
    schema: str
    name: str

    @classmethod
    def parse(cls, value: str) -> "TableName":
        schema, _, name = value.rpartition(".")
        return cls(schema or DEFAULT_SCHEMA, name)

    @property
    def qualified(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass
class SourceTable:
    schema: str
    name: str
    table_type: str
    columns: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResolvedIdentifiers:
    target_table: str
    ref_table: str | None = None


def fetch_tables(connection: Connection, table: TableName | None = None) -> list[SourceTable]:
    if table is None:
        rows = connection.execute(text(COLUMNS_QUERY.format(table_filter=""))).all()
    else:
        query = text(COLUMNS_QUERY.format(table_filter=TABLE_FILTER))
        rows = connection.execute(query, {"schema": table.schema, "name": table.name}).all()

    tables: dict[tuple[str, str], SourceTable] = {}
    for schema, name, table_type, column_name, data_type in rows:
        key = (schema, name)
        if key not in tables:
            tables[key] = SourceTable(schema, name, TABLE_TYPES.get(table_type, table_type.lower()))
        tables[key].columns[column_name] = data_type
    return list(tables.values())


def _require_table(connection: Connection, qualified_name: str) -> SourceTable:
    table = TableName.parse(qualified_name)
    found = fetch_tables(connection, table)
    if not found:
        raise IdentifierError(
            f"Tabela {table.qualified} nie istnieje w bazie źródłowej "
            "lub konto nie ma do niej dostępu."
        )
    return found[0]


def _require_column(table: SourceTable, column: str) -> str:
    if column not in table.columns:
        raise IdentifierError(
            f"Kolumna {column} nie istnieje w tabeli {table.schema}.{table.name}."
        )
    return table.columns[column]


def verify_rule_identifiers(connection: Connection, rule: Any) -> ResolvedIdentifiers:
    """Checks every identifier a rule puts into SQL; accepts the ORM model or the API schema."""
    target = _require_table(connection, rule.target_table)
    resolved = ResolvedIdentifiers(target_table=f"{target.schema}.{target.name}")
    if rule.rule_type == RuleType.CUSTOM_SQL:
        return resolved

    data_type = _require_column(target, rule.target_column)
    if rule.check_type == CheckType.RANGE and data_type not in NUMERIC_TYPES:
        raise IdentifierError(
            f"Kontrola RANGE wymaga kolumny liczbowej, a kolumna {rule.target_column} "
            f"ma typ {data_type}."
        )
    if rule.check_type == CheckType.FOREIGN_KEY:
        reference = _require_table(connection, rule.parameters["ref_table"])
        _require_column(reference, rule.parameters["ref_column"])
        return ResolvedIdentifiers(
            target_table=resolved.target_table,
            ref_table=f"{reference.schema}.{reference.name}",
        )
    return resolved


def verify_profiling_target(
    connection: Connection, table: str, column: str | None = None
) -> SourceTable:
    """Returns the table limited to the profiled columns; every identifier is whitelisted."""
    target = _require_table(connection, table)
    if column is not None:
        data_type = _require_column(target, column)
        return SourceTable(target.schema, target.name, target.table_type, {column: data_type})
    return target
