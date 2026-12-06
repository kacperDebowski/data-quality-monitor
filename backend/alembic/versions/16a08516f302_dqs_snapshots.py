"""dqs snapshots

Revision ID: 16a08516f302
Revises: 3b11ccd6a3d3
Create Date: 2026-12-06 16:55:49.211579

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "16a08516f302"
down_revision: str | Sequence[str] | None = "3b11ccd6a3d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "dqs_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("database_id", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(), nullable=False),
        sa.Column("dqs", sa.Float(), nullable=False),
        sa.Column("dimension_scores", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_id"],
            ["database_connections.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_dqs_snapshots_database_computed",
        "dqs_snapshots",
        ["database_id", "computed_at"],
        unique=False,
    )
    op.create_index(
        "ix_rule_execution_history_rule_time",
        "rule_execution_history",
        ["rule_id", "execution_time"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_rule_execution_history_rule_time", table_name="rule_execution_history")
    op.drop_index("ix_dqs_snapshots_database_computed", table_name="dqs_snapshots")
    op.drop_table("dqs_snapshots")
