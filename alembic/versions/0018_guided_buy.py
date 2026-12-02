"""0018 — guided buy: users.buy_guide_seen + orders.buyer_email.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: Union[str, Sequence[str], None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("buy_guide_seen", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("orders", sa.Column("buyer_email", sa.String(320), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "buyer_email")
    op.drop_column("users", "buy_guide_seen")
