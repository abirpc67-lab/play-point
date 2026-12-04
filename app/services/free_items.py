"""PLAY POINT — free-item claims (Avira, owner order 4 Dec 2026).

Avira Phantom VPN is a pure link flow: the bot gives the official
trial link and never learns whether anyone took it. The "✅ Avira
নিয়েছি" button is the claim event — one tap records the claim,
auto-approves it (no admin step, no admin DM) and auto-posts to the
Payment Proof group. One claim per user per item, FOREVER: a second
tap shows "already claimed" and posts nothing.

Free-attempt guard (owner order 4 Dec 2026): claims now live in the
uniform FreeClaim table (services/free_claims.py) shared with the
free Play Points account — one record design for every free offer,
so a user who removes/blocks the bot and restarts gets no second
chance (Telegram user ID is stable, the row survives). Legacy Avira
rows from free_item_claims are copied over by ensure_free_claims()
at startup.
"""
from __future__ import annotations

from app.models import FreeClaim
from app.services import free_claims as free_claims_svc
from app.services.free_claims import AVIRA_ITEM_KEY

__all__ = ["AVIRA_ITEM_KEY", "has_claimed", "record_claim"]


async def has_claimed(session, user_id: int, item_key: str = AVIRA_ITEM_KEY) -> bool:
    """True when this user already claimed this item — ever."""
    return await free_claims_svc.has_used(session, user_id, item_key)


async def record_claim(session, user, item_key: str = AVIRA_ITEM_KEY) -> FreeClaim | None:
    """Record a claim. Returns the new row, or None when the user
    already claimed this item (lifetime — the unique constraint is
    the backstop, so a double-tap race also yields None, never a
    second row or a second group post)."""
    return await free_claims_svc.mark_used(session, user.id, item_key)
