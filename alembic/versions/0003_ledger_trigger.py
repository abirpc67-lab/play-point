"""0003 — wallet_ledger immutability trigger (dialect-aware).

The ledger is append-only: UPDATE and DELETE on wallet_ledger are refused
by the database itself, on both PostgreSQL and SQLite.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    dialect = conn.dialect.name
    if dialect == "postgresql":
        op.execute("""
        CREATE OR REPLACE FUNCTION forbid_ledger_change()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'wallet_ledger is immutable';
        END;
        $$ LANGUAGE plpgsql;
        """)
        op.execute("""
        CREATE TRIGGER wallet_ledger_no_update
        BEFORE UPDATE ON wallet_ledger
        FOR EACH ROW EXECUTE FUNCTION forbid_ledger_change();
        """)
        op.execute("""
        CREATE TRIGGER wallet_ledger_no_delete
        BEFORE DELETE ON wallet_ledger
        FOR EACH ROW EXECUTE FUNCTION forbid_ledger_change();
        """)
    elif dialect == "sqlite":
        op.execute("""
        CREATE TRIGGER wallet_ledger_no_update
        BEFORE UPDATE ON wallet_ledger
        BEGIN
            SELECT RAISE(ABORT, 'wallet_ledger is immutable');
        END;
        """)
        op.execute("""
        CREATE TRIGGER wallet_ledger_no_delete
        BEFORE DELETE ON wallet_ledger
        BEGIN
            SELECT RAISE(ABORT, 'wallet_ledger is immutable');
        END;
        """)


def downgrade() -> None:
    conn = op.get_bind()
    dialect = conn.dialect.name
    if dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS wallet_ledger_no_update ON wallet_ledger;")
        op.execute("DROP TRIGGER IF EXISTS wallet_ledger_no_delete ON wallet_ledger;")
        op.execute("DROP FUNCTION IF EXISTS forbid_ledger_change();")
    elif dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS wallet_ledger_no_update;")
        op.execute("DROP TRIGGER IF EXISTS wallet_ledger_no_delete;")
