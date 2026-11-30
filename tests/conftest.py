"""PLAY POINT — pytest fixtures: temp SQLite DB per test + helpers."""
from __future__ import annotations

from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import PaymentMethod, Product
from app.services import products as products_svc
from app.services import users as users_svc

LEDGER_TRIGGERS = [
    """
    CREATE TRIGGER IF NOT EXISTS wallet_ledger_no_update
    BEFORE UPDATE ON wallet_ledger
    BEGIN
        SELECT RAISE(ABORT, 'wallet_ledger is immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS wallet_ledger_no_delete
    BEFORE DELETE ON wallet_ledger
    BEGIN
        SELECT RAISE(ABORT, 'wallet_ledger is immutable');
    END
    """,
]


@pytest.fixture(autouse=True)
def _force_join_off(monkeypatch):
    """Force-join is OFF in tests by default — the real .env sets
    FORCE_JOIN_CHAT_IDS, which would otherwise gate every /start test.
    Join tests opt back in with monkeypatch.setenv + cache_clear."""
    from app.config import get_settings  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in LEDGER_TRIGGERS:
            await conn.execute(text(stmt))
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s


@pytest_asyncio.fixture
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


async def make_user(session, telegram_id: int = 1001, username: str = "testuser"):
    user, created = await users_svc.get_or_create_user(
        session, telegram_id=telegram_id, username=username, first_name="Test"
    )
    return user


async def make_method(session, name: str = "bKash", number: str = "01712345678"):
    method = PaymentMethod(name=name, account_name="Play Point", account_number=number)
    session.add(method)
    await session.commit()
    return method


async def make_buy_product(session, name: str = "100 Points", buy_price="10.00"):
    product = await products_svc.create_product(session, name, "buy")
    await products_svc.set_price(session, product.id, buy_price=buy_price)
    return product


async def make_sell_product(session, kind: str = "play_credit", sell_rate="8.00"):
    product = await products_svc.create_product(session, f"{kind} sell", kind)
    await products_svc.set_price(session, product.id, sell_rate=sell_rate)
    return product
