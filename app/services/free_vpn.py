"""PLAY POINT — free VPN stock service (Avira Phantom VPN giveaway).

The admin stocks Avira accounts (one credential line each); the bot hands
exactly one to each claiming user and shows "out of stock" when empty —
mirroring @goriberbondhu_shop_bot's free Avira offer (owner order 30 Nov
18:54: stock system, bot auto-delivers).
"""
from __future__ import annotations

from sqlalchemy import func, select

from app.models import FreeVpnStock
from app.security import ValidationError
from app.utils import utcnow

AVIRA_ITEM_KEY = "avira_phantom_vpn"


async def available_count(session, item_key: str = AVIRA_ITEM_KEY) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(FreeVpnStock)
        .where(FreeVpnStock.item_key == item_key, FreeVpnStock.status == "available")
    )
    return int(result.scalar_one())


async def claimed_count(session, item_key: str = AVIRA_ITEM_KEY) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(FreeVpnStock)
        .where(FreeVpnStock.item_key == item_key, FreeVpnStock.status == "claimed")
    )
    return int(result.scalar_one())


async def add_stock(session, accounts: list[str], item_key: str = AVIRA_ITEM_KEY) -> int:
    """Store one available row per non-empty pasted line. Returns rows added."""
    lines = [line.strip() for line in accounts if line.strip()]
    if not lines:
        raise ValidationError("no accounts pasted")
    for line in lines:
        session.add(FreeVpnStock(item_key=item_key, account=line, status="available"))
    await session.commit()
    return len(lines)


async def get_user_claim(
    session, telegram_id: int, item_key: str = AVIRA_ITEM_KEY
) -> FreeVpnStock | None:
    """The account this user already claimed, if any (one per user)."""
    result = await session.execute(
        select(FreeVpnStock).where(
            FreeVpnStock.item_key == item_key,
            FreeVpnStock.status == "claimed",
            FreeVpnStock.claimed_by_telegram_id == telegram_id,
        )
    )
    return result.scalar_one_or_none()


async def claim(session, telegram_id: int, item_key: str = AVIRA_ITEM_KEY) -> FreeVpnStock | None:
    """Hand out the oldest available account to this user. None = out of stock.
    Callers must check get_user_claim first (one claim per user)."""
    result = await session.execute(
        select(FreeVpnStock)
        .where(FreeVpnStock.item_key == item_key, FreeVpnStock.status == "available")
        .order_by(FreeVpnStock.id)
        .limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    row.status = "claimed"
    row.claimed_by_telegram_id = telegram_id
    row.claimed_at = utcnow()
    await session.commit()
    return row
