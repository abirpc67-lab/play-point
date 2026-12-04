"""PLAY POINT — uniform free-claim guard (owner order 4 Dec 2026).

One free attempt per user per offer, FOREVER — a user who removes /
blocks the bot and restarts with a fresh /start gets NO second
chance: the Telegram user ID is stable across block/restart, the user
row survives (UserMiddleware get-or-creates by telegram_id), and the
FreeClaim row survives with it.

Item keys (one shared table, so future free offers reuse it):
- "free_account": the free USA Play Points account. Marked when the
  request is APPROVED (approve_request) — a REJECTED request is NOT
  a used attempt, so the wrong-password retry stays open. The user
  is told so in the rejection message.
- "avira": the Avira Phantom VPN free trial. Marked on the claim tap
  (auto-approved, no admin step).

The unique constraint on (user_id, item_key) is the backstop, so a
double-tap / double-submit race can never create a second row.
Legacy Avira rows from the old free_item_claims table are copied
here once by ensure_free_claims() at startup — no lifetime claim is
ever lost by the switch.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import FreeClaim, FreeItemClaim

FREE_ACCOUNT_ITEM_KEY = "free_account"
AVIRA_ITEM_KEY = "avira"


async def has_used(session, user_id: int, item_key: str) -> bool:
    """True when this user already used this free offer — ever."""
    result = await session.execute(
        select(FreeClaim.id)
        .where(FreeClaim.user_id == user_id)
        .where(FreeClaim.item_key == item_key)
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def used_items(session, user_id: int) -> set[str]:
    """Every free offer this user already used (for the dashboard /
    future offers that must know the user's free history)."""
    result = await session.execute(
        select(FreeClaim.item_key).where(FreeClaim.user_id == user_id)
    )
    return set(result.scalars().all())


async def mark_used(session, user_id: int, item_key: str) -> FreeClaim | None:
    """Record that this user used this free offer. Returns the new
    row, or None when the user already used it (lifetime — the
    unique constraint is the backstop, so a race also yields None,
    never a second row). Idempotent: safe to call on every approve /
    claim path."""
    if await has_used(session, user_id, item_key):
        return None
    claim = FreeClaim(user_id=user_id, item_key=item_key)
    session.add(claim)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return None
    return claim


async def migrate_legacy_claims(session) -> int:
    """Copy every legacy Avira row from free_item_claims into
    free_claims (same item_key "avira"). Idempotent — rows already
    copied are skipped via the unique constraint, so it is safe to
    run on every startup. Returns how many rows were newly copied."""
    result = await session.execute(select(FreeItemClaim))
    copied = 0
    for legacy in result.scalars().all():
        if await has_used(session, legacy.user_id, legacy.item_key):
            continue
        session.add(
            FreeClaim(user_id=legacy.user_id, item_key=legacy.item_key)
        )
        try:
            await session.commit()
            copied += 1
        except IntegrityError:
            await session.rollback()
    return copied
