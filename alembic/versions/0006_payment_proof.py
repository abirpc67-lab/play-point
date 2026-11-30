"""0006 — payment screenshot proof columns (owner order 30 Nov 22:28).

Buy orders and deposit requests must carry a payment screenshot:
the photo is stored on disk (proofs dir) and its filename recorded here.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("payment_proof_path", sa.String(length=512), nullable=True))
    op.add_column(
        "deposit_requests",
        sa.Column("payment_proof_path", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("deposit_requests", "payment_proof_path")
    op.drop_column("orders", "payment_proof_path")
