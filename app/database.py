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
    async with async_sessionmaker(eng, expire_on_commit=False)() as session:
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
