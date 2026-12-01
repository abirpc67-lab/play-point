"""0010 — free account wrong-password flow (owner order 1 Dec 2026).

The admin marks a password incorrect, the bot auto-replies asking the
user to reset (Forgot password) and send the NEW password. One wrong
password costs the user nothing — attempts are only counted.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("free_account_requests", sa.Column("password_incorrect", sa.Boolean(), nullable=True, server_default=sa.false()))
    op.add_column("free_account_requests", sa.Column("password_attempts", sa.Integer(), nullable=True, server_default="0"))
    op.add_column("free_account_requests", sa.Column("password_incorrect_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("free_account_requests", "password_incorrect_at")
    op.drop_column("free_account_requests", "password_attempts")
    op.drop_column("free_account_requests", "password_incorrect")
