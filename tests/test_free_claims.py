"""Uniform free-attempt guard (owner order 4 Dec 2026).

One free attempt per user per offer, FOREVER — a user who removes /
blocks the bot and restarts with a fresh /start gets NO second
chance: the Telegram user ID is stable across block/restart, the user
row survives (get-or-create by telegram_id), and the FreeClaim row
survives with it.

Covers: the free USA Play Points account (marked on APPROVAL — a
rejected request is NOT a used attempt, so the wrong-password retry
stays open) and the Avira free trial (marked on the claim tap).
The friendly "already used" message shows EARLY — before the user
types any email or password. Legacy Avira rows from free_item_claims
are copied over by the startup migration.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.database import ensure_free_claims
from app.models import FreeClaim, FreeItemClaim
from app.security import ValidationError
from app.services import free_accounts as free_acct_svc
from app.services import free_claims as free_claims_svc
from app.services import free_items as free_items_svc
from app.services import users as users_svc
from tests.conftest import make_sell_product, make_user
from tests.test_bot_handlers import FakeCallback, FakeState


async def _seed_user_product(session_factory, telegram_id: int):
    async with session_factory() as s:
        user = await make_user(s, telegram_id=telegram_id, username=f"u{telegram_id}")
        product = await make_sell_product(s, kind="play_credit")
        await s.commit()
        return user, product


# ---------------------------------------------------------------- service

async def test_mark_used_once_then_none(session_factory):
    user, _ = await _seed_user_product(session_factory, 7101)
    async with session_factory() as s:
        row = await free_claims_svc.mark_used(s, user.id, "avira")
        assert row is not None
        assert row.user_id == user.id
        assert row.item_key == "avira"
        assert await free_claims_svc.has_used(s, user.id, "avira") is True
        assert await free_claims_svc.has_used(s, user.id, "free_account") is False
        assert await free_claims_svc.used_items(s, user.id) == {"avira"}
        assert await free_claims_svc.mark_used(s, user.id, "avira") is None
    async with session_factory() as s:
        rows = (await s.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1  # race/double-mark never creates a second row


async def test_avira_claim_now_writes_free_claims(session_factory):
    """Avira moved to the uniform table — no FreeItemClaim rows."""
    user, _ = await _seed_user_product(session_factory, 7102)
    async with session_factory() as s:
        claim = await free_items_svc.record_claim(s, user)
        assert claim is not None
        assert isinstance(claim, FreeClaim)
        assert await free_items_svc.record_claim(s, user) is None
        assert (await s.execute(select(FreeItemClaim))).scalars().all() == []
        rows = (await s.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1
    assert rows[0].item_key == "avira"


async def test_legacy_claims_migrated(session_factory):
    """An Avira claim from before the guard (free_item_claims row)
    still counts — the user cannot claim again after the switch."""
    user, _ = await _seed_user_product(session_factory, 7103)
    async with session_factory() as s:
        s.add(FreeItemClaim(user_id=user.id, item_key="avira"))
        await s.commit()
        copied = await free_claims_svc.migrate_legacy_claims(s)
    assert copied == 1
    async with session_factory() as s:
        assert await free_claims_svc.has_used(s, user.id, "avira") is True
        assert await free_items_svc.record_claim(s, user) is None
        assert await free_claims_svc.migrate_legacy_claims(s) == 0  # idempotent


async def test_ensure_free_claims_copies_legacy_rows(engine, session_factory):
    """The startup ensure (raw SQL path used on Render) copies the
    legacy rows too — and is a no-op on the second run."""
    user, _ = await _seed_user_product(session_factory, 7104)
    async with session_factory() as s:
        s.add(FreeItemClaim(user_id=user.id, item_key="avira"))
        await s.commit()
    await ensure_free_claims(engine)
    async with session_factory() as s:
        assert await free_claims_svc.has_used(s, user.id, "avira") is True
    await ensure_free_claims(engine)  # second run: no duplicate rows
    async with session_factory() as s:
        rows = (await s.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1


# ---------------------------------------------------------------- free account

async def test_approved_marks_used_forever(session_factory):
    """Approve = the free attempt is used. No second request ever —
    not even after a remove/block + fresh /start."""
    user, product = await _seed_user_product(session_factory, 7105)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        await free_acct_svc.approve_request(s, req.id, 8502501681)
        assert await free_claims_svc.has_used(s, user.id, "free_account") is True
        with pytest.raises(ValidationError, match="already used your free attempt"):
            await free_acct_svc.create_request(s, user, product.id, "b@gmail.com", "pw456")


async def test_rejected_does_not_mark_used_retry_allowed(session_factory):
    """A rejected request is NOT a used attempt — the wrong-password
    retry stays open (one mistyped password never locks a user out)."""
    user, product = await _seed_user_product(session_factory, 7106)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        await free_acct_svc.reject_request(s, req.id, 8502501681)
        assert await free_claims_svc.has_used(s, user.id, "free_account") is False
        req2 = await free_acct_svc.create_request(s, user, product.id, "b@gmail.com", "pw456")
        assert req2.status == "pending"


async def test_block_restart_same_user_still_blocked(session_factory):
    """REGRESSION (owner order 4 Dec 2026): the user removes/blocks
    the bot and restarts — /start re-registers the SAME telegram_id,
    so the used attempt is still there and the flow refuses early."""
    user, product = await _seed_user_product(session_factory, 7107)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        await free_acct_svc.approve_request(s, req.id, 8502501681)
    # Fresh /start after block + restart: same telegram_id, same row.
    async with session_factory() as s:
        same_user, created = await users_svc.get_or_create_user(
            s, telegram_id=7107, username="u7107", first_name="Test",
        )
    assert created is False
    assert same_user.id == user.id
    async with session_factory() as s:
        assert await free_claims_svc.has_used(s, same_user.id, "free_account") is True
        with pytest.raises(ValidationError, match="already used your free attempt"):
            await free_acct_svc.create_request(s, same_user, product.id, "c@gmail.com", "pw789")


# ---------------------------------------------------------------- handlers

async def test_playpoints_menu_shows_used_message_early(session, session_factory):
    """The friendly message shows at the menu — before the user types
    any email or password — in both languages."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 7108, "usedone", "UsedOne")
    await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await session.commit()
    async with session_factory() as s:
        await free_claims_svc.mark_used(s, user.id, "free_account")
    for lang, needle in (("bn", "free attempt একবার"), ("en", "already used your free attempt")):
        cb = FakeCallback("free:playpoints", user_id=7108)
        await free_h.cb_free_playpoints(
            cb, db_user=user, lang=lang, session_factory=session_factory,
            state=FakeState(),
        )
        assert needle in cb.message.edited[0][0]


async def test_country_button_blocked_for_used_user(session, session_factory):
    """A stale country button cannot smuggle an already-used user
    into the flow — the backstop check fires before the email step."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.bot.handlers.free_items import FreeAccountStates  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 7109, "staleone", "StaleOne")
    usa = await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await session.commit()
    async with session_factory() as s:
        await free_claims_svc.mark_used(s, user.id, "free_account")
    state = FakeState()
    cb = FakeCallback(f"free:pp:country:{usa.id}", user_id=7109)
    await free_h.cb_free_pp_country(
        cb, db_user=user, lang="bn", session_factory=session_factory, state=state,
    )
    assert state.state != FreeAccountStates.email
    assert "free attempt একবার" in cb.message.edited[0][0]


async def test_avira_card_shows_link_for_already_claimed(session, session_factory):
    """Already claimed: the card shows the link + the already-claimed
    note right away — no second claim, no dead end."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 7110, "claimedone", "ClaimedOne")
    async with session_factory() as s:
        await free_claims_svc.mark_used(s, user.id, "avira")
    cb = FakeCallback("free:avira", user_id=7110)
    await free_h.cb_free_avira(cb, db_user=user, lang="en", session_factory=session_factory)
    text, keyboard = cb.message.edited[0]
    assert "already claimed" in text.lower()
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert len(url_buttons) == 1
    assert url_buttons[0].url == "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"
    async with session_factory() as s:
        rows = (await s.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1  # opening the card records nothing new
