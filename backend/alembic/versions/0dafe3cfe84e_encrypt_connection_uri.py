"""encrypt connection uri

Revision ID: 0dafe3cfe84e
Revises: b63035917731
Create Date: 2026-12-06 15:35:45.690366

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from cryptography.fernet import Fernet

from config import get_settings

# revision identifiers, used by Alembic.
revision: str = "0dafe3cfe84e"
down_revision: str | Sequence[str] | None = "b63035917731"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLAIN_URI_MAX_LENGTH = 255

# Lightweight table definition, so the data migration does not depend on the current models.
connections = sa.table(
    "database_connections",
    sa.column("id", sa.Integer),
    sa.column("connection_uri", sa.String),
    sa.column("connection_uri_encrypted", sa.Text),
)


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def upgrade() -> None:
    op.add_column(
        "database_connections", sa.Column("connection_uri_encrypted", sa.Text(), nullable=True)
    )

    bind = op.get_bind()
    fernet = _fernet()
    rows = bind.execute(sa.select(connections.c.id, connections.c.connection_uri)).all()
    for row_id, plain_uri in rows:
        bind.execute(
            connections.update()
            .where(connections.c.id == row_id)
            .values(connection_uri_encrypted=fernet.encrypt(plain_uri.encode("utf-8")).decode())
        )

    op.alter_column("database_connections", "connection_uri_encrypted", nullable=False)
    op.drop_column("database_connections", "connection_uri")


def downgrade() -> None:
    op.add_column(
        "database_connections",
        sa.Column("connection_uri", sa.String(length=PLAIN_URI_MAX_LENGTH), nullable=True),
    )

    bind = op.get_bind()
    fernet = _fernet()
    rows = bind.execute(sa.select(connections.c.id, connections.c.connection_uri_encrypted)).all()
    for row_id, token in rows:
        plain_uri = fernet.decrypt(token.encode()).decode("utf-8")
        if len(plain_uri) > PLAIN_URI_MAX_LENGTH:
            raise RuntimeError(
                f"Adres URI połączenia {row_id} jest dłuższy niż {PLAIN_URI_MAX_LENGTH} znaków "
                "i nie mieści się w kolumnie connection_uri."
            )
        bind.execute(
            connections.update().where(connections.c.id == row_id).values(connection_uri=plain_uri)
        )

    op.alter_column("database_connections", "connection_uri", nullable=False)
    op.drop_column("database_connections", "connection_uri_encrypted")
