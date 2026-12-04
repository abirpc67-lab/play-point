"""PLAY POINT — async database setup (SQLAlchemy 2.x).

PostgreSQL (asyncpg) is the production target; SQLite (aiosqlite) is the
local development fallback. Both go through the same models — no code
changes are needed when switching ``DATABASE_URL``.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

logger = logging.getLogger("play_point.db")


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str | None = None) -> AsyncEngine:
    settings = get_settings()
    url = database_url or settings.database_url
    if url.startswith("sqlite"):
        # Ensure the parent folder of a file-based SQLite DB exists.
        path_part = url.split("sqlite+aiosqlite:///")[-1].split("?")[0]
        if path_part and path_part != ":memory:":
            Path(path_part).parent.mkdir(parents=True, exist_ok=True)
        return create_async_engine(url, connect_args={"check_same_thread": False})
    return create_async_engine(url, pool_pre_ping=True)


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = build_engine()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(), expire_on_commit=False, class_=AsyncSession
        )
    return _session_factory


def new_session() -> AsyncSession:
    return get_session_factory()()


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency — one session per request."""
    async with new_session() as session:
        yield session


async def ensure_payment_proof_columns(engine: AsyncEngine | None = None) -> None:
    """Add the payment-proof columns if an existing database lacks them.

    The Render database was built by ``create_all`` (no alembic_version
    table), so migrations never run there — this idempotent check is what
    actually adds the columns on deploy. Runs on every startup; a no-op
    when the columns already exist (fresh DBs get them from create_all).
    """
    eng = engine or get_engine()
    columns = (("orders", "payment_proof_path"), ("deposit_requests", "payment_proof_path"))
    async with eng.begin() as conn:
        if eng.dialect.name == "sqlite":
            for table, column in columns:
                rows = await conn.execute(text(f"PRAGMA table_info({table})"))
                if column not in {row[1] for row in rows}:
                    await conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR(512)")
                    )
                    logger.info("Added missing column %s.%s", table, column)
        else:
            for table, column in columns:
                await conn.execute(
                    text(
                        f"ALTER TABLE {table} ADD COLUMN "
                        f"IF NOT EXISTS {column} VARCHAR(512)"
                    )
                )


async def ensure_free_account_columns(engine: AsyncEngine | None = None) -> None:
    """Add the professional code-flow columns to free_account_requests
    when an existing database lacks them. Same pattern as the payment
    proof columns: the Render database was built by ``create_all`` (no
    alembic_version table), so migrations never run there — this
    idempotent check is what actually adds the columns on deploy.
    Runs on every startup; a no-op when the columns already exist."""
    eng = engine or get_engine()
    columns = (
        ("code_type", "VARCHAR(32)"),
        ("code_note", "VARCHAR(512)"),
        ("code_requested_at", "DATETIME"),
        ("code_value", "VARCHAR(512)"),
        ("code_received_at", "DATETIME"),
        ("logged_out", "BOOLEAN"),
        ("logged_out_at", "DATETIME"),
        ("password_incorrect", "BOOLEAN"),
        ("password_attempts", "INTEGER"),
        ("password_incorrect_at", "DATETIME"),
        # Play Points Perks (owner order 4 Dec 2026): optional 20 BDT
        # one-time add-on, paid by TrxID + screenshot before confirm.
        ("perks_enabled", "BOOLEAN"),
        ("perks_fee_bdt", "NUMERIC(19, 4)"),
        ("perks_reference", "VARCHAR(128)"),
        ("perks_proof_path", "VARCHAR(512)"),
        ("perks_status", "VARCHAR(16)"),
    )
    async with eng.begin() as conn:
        if eng.dialect.name == "sqlite":
            rows = await conn.execute(text("PRAGMA table_info(free_account_requests)"))
            existing = {row[1] for row in rows}
            for column, col_type in columns:
                if column not in existing:
                    if column in ("logged_out", "password_incorrect", "password_attempts", "perks_enabled"):
                        default = " DEFAULT 0"
                    elif column == "perks_status":
                        default = " DEFAULT 'none'"
                    else:
                        default = ""
                    await conn.execute(
                        text(f"ALTER TABLE free_account_requests ADD COLUMN {column} {col_type}{default}")
                    )
                    logger.info("Added missing column free_account_requests.%s", column)
        else:
            for column, col_type in columns:
                await conn.execute(
                    text(
                        f"ALTER TABLE free_account_requests ADD COLUMN "
                        f"IF NOT EXISTS {column} {col_type}"
                    )
                )


async def ensure_batch4_columns(engine: AsyncEngine | None = None) -> None:
    """Smart batch 4: add the User.stars / User.birthday and
    Announcement.scheduled_at / Announcement.sent_at columns when an
    existing database lacks them. Same pattern as the free-account
    columns: the Render database was built by ``create_all`` (no
    alembic_version table), so migrations never run there — this
    idempotent check is what actually adds the columns on deploy."""
    eng = engine or get_engine()
    tables = {
        "users": (("stars", "INTEGER", " DEFAULT 0"), ("birthday", "DATE", "")),
        "announcements": (("scheduled_at", "DATETIME", ""), ("sent_at", "DATETIME", "")),
    }
    async with eng.begin() as conn:
        for table, columns in tables.items():
            if eng.dialect.name == "sqlite":
                rows = await conn.execute(text(f"PRAGMA table_info({table})"))
                existing = {row[1] for row in rows}
                for column, col_type, default in columns:
                    if column not in existing:
                        await conn.execute(
                            text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}{default}")
                        )
                        logger.info("Added missing column %s.%s", table, column)
            else:
                for column, col_type, _default in columns:
                    await conn.execute(
                        text(
                            f"ALTER TABLE {table} ADD COLUMN "
                            f"IF NOT EXISTS {column} {col_type}"
                        )
                    )


async def ensure_language_set_column(engine: AsyncEngine | None = None) -> None:
    """Post-join language picker: add users.language_set when an existing
    database lacks it. Same pattern as the batch-4 columns: the Render
    database was built by ``create_all`` (no alembic_version table), so
    migrations never run there — this idempotent check is what actually
    adds the column on deploy."""
    eng = engine or get_engine()
    async with eng.begin() as conn:
        if eng.dialect.name == "sqlite":
            rows = await conn.execute(text("PRAGMA table_info(users)"))
            existing = {row[1] for row in rows}
            if "language_set" not in existing:
                await conn.execute(
                    text("ALTER TABLE users ADD COLUMN language_set BOOLEAN DEFAULT 0")
                )
                logger.info("Added missing column users.language_set")
        else:
            await conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN "
                    "IF NOT EXISTS language_set BOOLEAN"
                )
            )


async def ensure_user_message_kind_column(engine: AsyncEngine | None = None) -> None:
    """Live session view: add user_messages.kind when an existing
    database lacks it. Same pattern as the other ensure_* helpers:
    the Render database was built by ``create_all`` (no alembic_version
    table), so migrations never run there — this idempotent check is
    what actually adds the column on deploy."""
    eng = engine or get_engine()
    async with eng.begin() as conn:
        if eng.dialect.name == "sqlite":
            rows = await conn.execute(text("PRAGMA table_info(user_messages)"))
            existing = {row[1] for row in rows}
            if "kind" not in existing:
                await conn.execute(
                    text("ALTER TABLE user_messages ADD COLUMN kind VARCHAR(8) DEFAULT 'user'")
                )
                logger.info("Added missing column user_messages.kind")
        else:
            await conn.execute(
                text(
                    "ALTER TABLE user_messages ADD COLUMN "
                    "IF NOT EXISTS kind VARCHAR(8) DEFAULT 'user'"
                )
            )


async def ensure_guided_buy_columns(engine: AsyncEngine | None = None) -> None:
    """Guided buy (owner order 2 Dec 2026): add users.buy_guide_seen
    (first-time guide flag) and orders.buyer_email (Google email the
    buyer wants the account delivered to) when an existing database
    lacks them. Same pattern as the other ensure_* helpers: the Render
    database was built by ``create_all`` (no alembic_version table), so
    migrations never run there — this idempotent check is what actually
    adds the columns on deploy.

    Urgent fix (owner order 3 Dec 2026, ~21:12): also adds
    orders.buyer_password — the buy flow asked for the email only, so
    the admin could never log in to enable Play Points.
    """
    eng = engine or get_engine()
    tables = {
        "users": (("buy_guide_seen", "BOOLEAN", " DEFAULT 0"),),
        "orders": (
            ("buyer_email", "VARCHAR(320)", ""),
            ("buyer_password", "VARCHAR(320)", ""),
        ),
    }
    async with eng.begin() as conn:
        for table, columns in tables.items():
            if eng.dialect.name == "sqlite":
                rows = await conn.execute(text(f"PRAGMA table_info({table})"))
                existing = {row[1] for row in rows}
                for column, col_type, default in columns:
                    if column not in existing:
                        await conn.execute(
                            text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}{default}")
                        )
                        logger.info("Added missing column %s.%s", table, column)
            else:
                for column, col_type, _default in columns:
                    await conn.execute(
                        text(
                            f"ALTER TABLE {table} ADD COLUMN "
                            f"IF NOT EXISTS {column} {col_type}"
                        )
                    )


async def ensure_free_claims(engine: AsyncEngine | None = None) -> None:
    """Free-attempt guard (owner order 4 Dec 2026): copy every legacy
    Avira row from free_item_claims into the uniform free_claims
    table, so no lifetime claim is lost by the switch. Same pattern
    as the other ensure_* helpers: the Render database was built by
    ``create_all`` (no alembic_version table), so migrations never
    run there — this idempotent copy is what actually migrates the
    rows on deploy. Runs on every startup; a no-op once copied
    (the unique constraint skips rows already there)."""
    eng = engine or get_engine()
    async with eng.begin() as conn:
        if eng.dialect.name == "sqlite":
            result = await conn.execute(text(
                "INSERT OR IGNORE INTO free_claims "
                "(user_id, item_key, created_at, updated_at) "
                "SELECT user_id, item_key, created_at, updated_at "
                "FROM free_item_claims"
            ))
        else:
            result = await conn.execute(text(
                "INSERT INTO free_claims "
                "(user_id, item_key, created_at, updated_at) "
                "SELECT user_id, item_key, created_at, updated_at "
                "FROM free_item_claims "
                "ON CONFLICT (user_id, item_key) DO NOTHING"
            ))
        if result.rowcount:
            logger.info(
                "Migrated %s legacy free-item claims into free_claims.",
                result.rowcount,
            )


async def init_db(engine: AsyncEngine | None = None) -> None:
    """Create all tables (if missing) and ensure the system-settings row."""
    from app.models import SystemSetting  # noqa: PLC0415 — avoid circular import

    eng = engine or get_engine()
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Ledger immutability trigger (same as Alembic 0003) so the runtime
        # path is protected even when migrations were not run.
        if eng.dialect.name == "sqlite":
            await conn.execute(text(
                "CREATE TRIGGER IF NOT EXISTS wallet_ledger_no_update "
                "BEFORE UPDATE ON wallet_ledger BEGIN "
                "SELECT RAISE(ABORT, 'wallet_ledger is immutable'); END"
            ))
            await conn.execute(text(
                "CREATE TRIGGER IF NOT EXISTS wallet_ledger_no_delete "
                "BEFORE DELETE ON wallet_ledger BEGIN "
                "SELECT RAISE(ABORT, 'wallet_ledger is immutable'); END"
            ))
    await ensure_payment_proof_columns(eng)
    await ensure_free_account_columns(eng)
    await ensure_batch4_columns(eng)
    await ensure_language_set_column(eng)
    await ensure_user_message_kind_column(eng)
    await ensure_guided_buy_columns(eng)
    await ensure_free_claims(eng)
    async with async_sessionmaker(eng, expire_on_commit=False)() as session:
        from app.services import ready_messages as ready_svc  # noqa: PLC0415
        added = await ready_svc.ensure_seed(session)
        if added:
            logger.info("Seeded %s ready messages.", added)
        result = await session.execute(select(SystemSetting).limit(1))
        if result.scalar_one_or_none() is None:
            session.add(
                SystemSetting(
                    key="maintenance_mode",
                    value="false",
                    description="When true, non-admin users see a maintenance message.",
                )
            )
            await session.commit()
            logger.info("System settings row created (maintenance_mode=false).")
    logger.info("Database initialised.")


async def close_db() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
