"""0013 — user stars + birthday (smart batch 4 #47, #50).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: Union[str, Sequence[str], None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("stars", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("birthday", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "birthday")
    op.drop_column("users", "stars")
