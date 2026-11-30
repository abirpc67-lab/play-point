"""0004 — force-join verification flag on users.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    dialect = conn.dialect.name
    if dialect == "postgresql":
        default = "false"
    else:  # sqlite
        default = "0"
    op.add_column(
        "users",
        sa.Column(
            "join_verified", sa.Boolean(), nullable=False, server_default=default
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "join_verified")
