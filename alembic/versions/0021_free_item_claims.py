"""0021 — free-item claims (Avira auto approve + auto post, owner order 4 Dec 2026).

New table free_item_claims: one row per user per item, FOREVER — the
unique constraint on (user_id, item_key) enforces one Avira claim
ever, not one per day. The Render database is built by create_all,
so the table appears there on deploy without this migration running.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: Union[str, Sequence[str], None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "free_item_claims",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("item_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "item_key", name="uq_free_item_claim_user_item"),
    )


def downgrade() -> None:
    op.drop_table("free_item_claims")
