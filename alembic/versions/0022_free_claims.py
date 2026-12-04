"""0022 — uniform free claims (free-attempt guard, owner order 4 Dec 2026).

New table free_claims: one row per user per free offer, FOREVER —
the unique constraint on (user_id, item_key) enforces one free
attempt ever, shared by the free Play Points account ("free_account",
marked on approval) and the Avira free trial ("avira", marked on
the claim tap). Legacy Avira rows are copied from free_item_claims
by ensure_free_claims() at startup (the Render database is built by
create_all, so the table appears there on deploy without this
migration running).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: Union[str, Sequence[str], None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "free_claims",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("item_key", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "item_key", name="uq_free_claim_user_item"),
    )


def downgrade() -> None:
    op.drop_table("free_claims")
