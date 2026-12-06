"""rule and execution history fields

Revision ID: 3b11ccd6a3d3
Revises: 0dafe3cfe84e
Create Date: 2026-12-06 15:54:53.191890

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "3b11ccd6a3d3"
down_revision: str | Sequence[str] | None = "0dafe3cfe84e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# create_type=False: the types are created explicitly, because op.add_column does not emit
# CREATE TYPE for PostgreSQL enums.
check_type_enum = postgresql.ENUM(
    "NULL_CHECK", "DUPLICATE", "REGEX", "RANGE", "FOREIGN_KEY", name="checktype", create_type=False
)
dimension_enum = postgresql.ENUM(
    "COMPLETENESS",
    "UNIQUENESS",
    "CONSISTENCY",
    "FORMAT",
    name="qualitydimension",
    create_type=False,
)
trigger_enum = postgresql.ENUM("MANUAL", "SCHEDULED", name="executiontrigger", create_type=False)
NEW_ENUMS = (check_type_enum, dimension_enum, trigger_enum)

RULE_CHECK_CONSTRAINTS = {
    "ck_validation_rules_type_consistency": (
        "(rule_type = 'BUILT_IN' AND check_type IS NOT NULL) OR "
        "(rule_type = 'CUSTOM_SQL' AND check_type IS NULL AND custom_sql IS NOT NULL)"
    ),
    "ck_validation_rules_max_anomaly_ratio_range": (
        "max_anomaly_ratio >= 0 AND max_anomaly_ratio <= 1"
    ),
    "ck_validation_rules_weight_positive": "weight > 0",
    "ck_validation_rules_interval_positive": "interval_minutes IS NULL OR interval_minutes > 0",
}


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in NEW_ENUMS:
        enum_type.create(bind, checkfirst=True)

    op.alter_column("rule_execution_history", "result_value", new_column_name="anomaly_count")
    op.add_column(
        "rule_execution_history",
        sa.Column("trigger", trigger_enum, server_default="MANUAL", nullable=False),
    )
    op.add_column("rule_execution_history", sa.Column("rows_scanned", sa.Integer(), nullable=True))
    op.add_column("rule_execution_history", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column("rule_execution_history", sa.Column("anomaly_ratio", sa.Float(), nullable=True))
    op.add_column("rule_execution_history", sa.Column("zscore", sa.Float(), nullable=True))
    op.add_column(
        "rule_execution_history",
        sa.Column("is_outlier", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    op.add_column("validation_rules", sa.Column("check_type", check_type_enum, nullable=True))
    op.add_column("validation_rules", sa.Column("dimension", dimension_enum, nullable=True))
    op.add_column(
        "validation_rules",
        sa.Column("parameters", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.add_column("validation_rules", sa.Column("total_sql", sa.Text(), nullable=True))
    op.add_column(
        "validation_rules",
        sa.Column("max_anomaly_ratio", sa.Float(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "validation_rules",
        sa.Column("weight", sa.Float(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column("validation_rules", sa.Column("interval_minutes", sa.Integer(), nullable=True))
    op.add_column(
        "validation_rules",
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column("validation_rules", sa.Column("next_run_at", sa.DateTime(), nullable=True))

    broken_ids = (
        bind.execute(
            sa.text(
                "SELECT id FROM validation_rules "
                "WHERE rule_type = 'CUSTOM_SQL' AND (custom_sql IS NULL OR btrim(custom_sql) = '') "
                "ORDER BY id"
            )
        )
        .scalars()
        .all()
    )
    if broken_ids:
        raise RuntimeError(
            "Reguły CUSTOM_SQL bez zapytania custom_sql nie spełniają nowego schematu: "
            f"{', '.join(map(str, broken_ids))}. Uzupełnij zapytanie lub usuń reguły "
            "i ponów migrację."
        )

    # The previous engine ran only NULL checks for BUILT_IN rules (ADR-009: completeness).
    # Existing CUSTOM_SQL rules get CONSISTENCY, which can be changed per rule later.
    op.execute(
        "UPDATE validation_rules SET check_type = 'NULL_CHECK', dimension = 'COMPLETENESS' "
        "WHERE rule_type = 'BUILT_IN'"
    )
    op.execute(
        "UPDATE validation_rules SET dimension = 'CONSISTENCY' WHERE rule_type = 'CUSTOM_SQL'"
    )
    op.alter_column("validation_rules", "dimension", nullable=False)

    for name, condition in RULE_CHECK_CONSTRAINTS.items():
        op.create_check_constraint(name, "validation_rules", condition)


def downgrade() -> None:
    for name in RULE_CHECK_CONSTRAINTS:
        op.drop_constraint(name, "validation_rules", type_="check")

    for column in (
        "next_run_at",
        "is_active",
        "interval_minutes",
        "weight",
        "max_anomaly_ratio",
        "total_sql",
        "parameters",
        "dimension",
        "check_type",
    ):
        op.drop_column("validation_rules", column)

    for column in (
        "is_outlier",
        "zscore",
        "anomaly_ratio",
        "duration_ms",
        "rows_scanned",
        "trigger",
    ):
        op.drop_column("rule_execution_history", column)
    op.alter_column("rule_execution_history", "anomaly_count", new_column_name="result_value")

    bind = op.get_bind()
    for enum_type in NEW_ENUMS:
        enum_type.drop(bind, checkfirst=True)
