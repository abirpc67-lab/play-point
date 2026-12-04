"""0020 — Play Points Perks on free accounts (owner order 4 Dec 2026).

Adds the optional Perks add-on columns to free_account_requests:
perks_enabled, perks_fee_bdt (20 BDT one-time), perks_reference
(TrxID), perks_proof_path (perks_<id>.jpg), perks_status
(none | pending | approved | rejected).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: Union[str, Sequence[str], None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("free_account_requests", sa.Column("perks_enabled", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("free_account_requests", sa.Column("perks_fee_bdt", sa.Numeric(19, 4), nullable=True))
    op.add_column("free_account_requests", sa.Column("perks_reference", sa.String(128), nullable=True))
    op.add_column("free_account_requests", sa.Column("perks_proof_path", sa.String(512), nullable=True))
    op.add_column("free_account_requests", sa.Column("perks_status", sa.String(16), nullable=False, server_default="none"))


def downgrade() -> None:
    op.drop_column("free_account_requests", "perks_status")
    op.drop_column("free_account_requests", "perks_proof_path")
    op.drop_column("free_account_requests", "perks_reference")
    op.drop_column("free_account_requests", "perks_fee_bdt")
    op.drop_column("free_account_requests", "perks_enabled")
