"""0017 — live session view: kind on user_messages ('user'/'tap'/'bot').

Owner order 1 Dec 2026: the Messages chat view must feel like watching
the user use the bot live — typed messages, button taps and bot replies
all appear. Render's DB is built by create_all (no alembic_version),
so the model + ensure_user_message_kind_column() in database.py is what
actually adds the column there; this migration keeps the repo's chain
complete for other environments.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: Union[str, Sequence[str], None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user_messages",
        sa.Column("kind", sa.String(length=8), nullable=False, server_default="user"),
    )


def downgrade() -> None:
    op.drop_column("user_messages", "kind")
