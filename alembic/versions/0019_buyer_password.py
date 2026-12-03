"""0019 — buy flow password: orders.buyer_password.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: Union[str, Sequence[str], None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("buyer_password", sa.String(320), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "buyer_password")
