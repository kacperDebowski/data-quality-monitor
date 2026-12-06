"""notifications and dqs alert threshold

Revision ID: f594ce4bbd4b
Revises: b4497e3e9166
Create Date: 2026-12-06 19:27:41.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f594ce4bbd4b"
down_revision: str | Sequence[str] | None = "b4497e3e9166"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Created and dropped explicitly; drop_table does not remove the PostgreSQL enum type.
notification_kind_enum = postgresql.ENUM(
    "DQS_BELOW_THRESHOLD",
    "RULE_FAILED",
    "STATISTICAL_OUTLIER",
    name="notificationkind",
    create_type=False,
)
THRESHOLD_CHECK = "ck_database_connections_dqs_alert_threshold_range"


def upgrade() -> None:
    """Upgrade schema."""
    notification_kind_enum.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("database_id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=True),
        sa.Column("kind", notification_kind_enum, nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["database_id"], ["database_connections.id"]),
        sa.ForeignKeyConstraint(["rule_id"], ["validation_rules.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notifications_database_created",
        "notifications",
        ["database_id", "created_at"],
        unique=False,
    )
    op.add_column(
        "database_connections", sa.Column("dqs_alert_threshold", sa.Float(), nullable=True)
    )
    # Autogenerate does not detect CHECK constraints; mirrors the model definition.
    op.create_check_constraint(
        THRESHOLD_CHECK,
        "database_connections",
        "dqs_alert_threshold IS NULL OR (dqs_alert_threshold >= 0 AND dqs_alert_threshold <= 1)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(THRESHOLD_CHECK, "database_connections", type_="check")
    op.drop_column("database_connections", "dqs_alert_threshold")
    op.drop_index("ix_notifications_database_created", table_name="notifications")
    op.drop_table("notifications")
    notification_kind_enum.drop(op.get_bind(), checkfirst=True)
