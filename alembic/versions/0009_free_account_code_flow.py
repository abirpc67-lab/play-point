"""0009 — free account professional code flow (owner order 1 Dec 2026).

The admin requests WHATEVER code Google asks for (otp / approve /
backup / other + note), the user sends it, and the admin marks
"logged out" on his phone before approve unlocks.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = [
    ("code_type", sa.String(length=32)),
    ("code_note", sa.String(length=512)),
    ("code_requested_at", sa.DateTime(timezone=True)),
    ("code_value", sa.String(length=512)),
    ("code_received_at", sa.DateTime(timezone=True)),
    ("logged_out", sa.Boolean(), False),
    ("logged_out_at", sa.DateTime(timezone=True)),
]


def upgrade() -> None:
    for name, col_type, *default in _COLUMNS:
        kwargs = {}
        if default:
            kwargs["server_default"] = sa.false() if default[0] is False else default[0]
        op.add_column("free_account_requests", sa.Column(name, col_type, nullable=True, **kwargs))


def downgrade() -> None:
    for name, *_ in _COLUMNS:
        op.drop_column("free_account_requests", name)
