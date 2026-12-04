"""PLAY POINT — free-item claims (Avira, owner order 4 Dec 2026).

Avira Phantom VPN is a pure link flow: the bot gives the official
trial link and never learns whether anyone took it. The "✅ Avira
নিয়েছি" button is the claim event — one tap records the claim,
auto-approves it (no admin step, no admin DM) and auto-posts to the
Payment Proof group. One claim per user per item, FOREVER: a second
tap shows "already claimed" and posts nothing.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import FreeItemClaim

AVIRA_ITEM_KEY = "avira"


async def has_claimed(session, user_id: int, item_key: str = AVIRA_ITEM_KEY) -> bool:
    """True when this user already claimed this item — ever."""
    result = await session.execute(
        select(FreeItemClaim.id)
        .where(FreeItemClaim.user_id == user_id)
        .where(FreeItemClaim.item_key == item_key)
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def record_claim(session, user, item_key: str = AVIRA_ITEM_KEY) -> FreeItemClaim | None:
    """Record a claim. Returns the new row, or None when the user
    already claimed this item (lifetime — the unique constraint is
    the backstop, so a double-tap race also yields None, never a
    second row or a second group post)."""
    if await has_claimed(session, user.id, item_key):
        return None
    claim = FreeItemClaim(user_id=user.id, item_key=item_key)
    session.add(claim)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return None
    return claim
