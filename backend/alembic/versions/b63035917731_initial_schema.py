"""initial schema

Revision ID: b63035917731
Revises:
Create Date: 2026-12-06 15:22:26.588886

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b63035917731"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "database_connections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("connection_uri", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_connections_id"), "database_connections", ["id"], unique=False
    )
    op.create_table(
        "validation_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("database_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("rule_type", sa.Enum("BUILT_IN", "CUSTOM_SQL", name="ruletype"), nullable=False),
        sa.Column("target_table", sa.String(length=100), nullable=False),
        sa.Column("target_column", sa.String(length=100), nullable=True),
        sa.Column("custom_sql", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["database_id"],
            ["database_connections.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_validation_rules_id"), "validation_rules", ["id"], unique=False)
    op.create_table(
        "rule_execution_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("execution_time", sa.DateTime(), nullable=True),
        sa.Column(
            "status", sa.Enum("SUCCESS", "FAILED", "ERROR", name="executionstatus"), nullable=False
        ),
        sa.Column("result_value", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["validation_rules.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_rule_execution_history_id"), "rule_execution_history", ["id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_rule_execution_history_id"), table_name="rule_execution_history")
    op.drop_table("rule_execution_history")
    op.drop_index(op.f("ix_validation_rules_id"), table_name="validation_rules")
    op.drop_table("validation_rules")
    op.drop_index(op.f("ix_database_connections_id"), table_name="database_connections")
    op.drop_table("database_connections")
    # drop_table does not remove PostgreSQL enum types created implicitly by create_table.
    sa.Enum(name="executionstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="ruletype").drop(op.get_bind(), checkfirst=True)
