"""profiling results

Revision ID: b4497e3e9166
Revises: 1d5b879cfe58
Create Date: 2026-12-06 19:04:19.949994

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4497e3e9166"
down_revision: str | Sequence[str] | None = "1d5b879cfe58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "profiling_results",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("database_id", sa.Integer(), nullable=False),
        sa.Column("target_table", sa.String(length=255), nullable=False),
        sa.Column("target_column", sa.String(length=100), nullable=False),
        sa.Column("profiled_at", sa.DateTime(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("null_count", sa.Integer(), nullable=False),
        sa.Column("distinct_count", sa.Integer(), nullable=False),
        sa.Column("min_value", sa.Text(), nullable=True),
        sa.Column("max_value", sa.Text(), nullable=True),
        sa.Column("value_distribution", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_id"],
            ["database_connections.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_profiling_results_lookup",
        "profiling_results",
        ["database_id", "target_table", "target_column", "profiled_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_profiling_results_lookup", table_name="profiling_results")
    op.drop_table("profiling_results")
