"""Avira auto approve + auto post (owner order 4 Dec 2026), link gated
behind the claim (loophole fix, same day).

Covers: the Avira card shows NO trial link before claiming (only the
"🎁 Claim Avira Free" button); the first tap records the claim, posts
to the Payment Proof group ONLY (never the Main group) and reveals
the link; a repeat tap shows the link again with no new claim row
and no new post; the best-effort rule (a failed post never breaks
the claim, the confirmation or the link reveal); no admin DM; and
the legacy free:avira:claim button still opening the card without
claiming or posting.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models import FreeClaim
from app.services import free_items as free_items_svc
from app.services import group_posts as group_posts_svc
from app.services import users as users_svc
from tests.test_bot_handlers import FakeCallback, FakeState

PROOF_GROUP = -1006095775950  # PLAY POINT | Payment Proof
MAIN_GROUP = -5362892194  # PLAY POINT | Main & Support — must NEVER get the post


class FakeBot:
    """Stand-in for aiogram Bot.send_message in group-post tests."""

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.sent_messages: list = []

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fail:
            raise RuntimeError("telegram down")
        self.sent_messages.append((chat_id, text))


@pytest.fixture
def fake_state():
    return FakeState()


# ---------------------------------------------------------------- text

def test_build_claim_text_satu_digital_style():
    text = group_posts_svc.build_free_item_claim_text(
        ref="AVIRA-7", item_name="✨ Avira Phantom VPN (3 Months) — Free",
        buyer_name="Rahim", buyer_telegram_id=771,
    )
    assert "🎁 Free Item Claimed" in text
    assert "👤 User : R••• (771••••••)" in text
    assert "🛍️ Item : ✨ Avira Phantom VPN (3 Months) — Free" in text
    assert "💰 Total : FREE" in text
    assert "🆔 Ref ID : AVIRA-7" in text
    assert "📅 " in text
    assert "Method" not in text  # no payment fields — it was free
    assert "TrxID" not in text


async def test_post_claim_goes_to_proof_group_only():
    bot = FakeBot()
    ok = await group_posts_svc.post_free_item_claimed(
        bot, claim_id=7, item_name="✨ Avira Phantom VPN (3 Months) — Free",
        buyer_name="Rahim", buyer_telegram_id=771,
    )
    assert ok is True
    assert len(bot.sent_messages) == 1
    chat_id, text = bot.sent_messages[0]
    assert chat_id == PROOF_GROUP
    assert chat_id != MAIN_GROUP
    assert "Free Item Claimed" in text
    assert "AVIRA-7" in text


async def test_post_claim_failure_returns_false_no_raise():
    bot = FakeBot(fail=True)
    ok = await group_posts_svc.post_free_item_claimed(
        bot, claim_id=7, item_name="✨ Avira Phantom VPN (3 Months) — Free",
    )
    assert ok is False
    assert bot.sent_messages == []


async def test_post_claim_no_bot_returns_false():
    ok = await group_posts_svc.post_free_item_claimed(
        None, claim_id=7, item_name="✨ Avira Phantom VPN (3 Months) — Free",
    )
    assert ok is False


# ---------------------------------------------------------------- service

async def test_record_claim_once_then_none(session, session_factory):
    user, _ = await users_svc.get_or_create_user(session, 901, "claimer", "Claimer")
    async with session_factory() as s:
        claim = await free_items_svc.record_claim(s, user)
    assert claim is not None
    assert claim.user_id == user.id
    assert claim.item_key == "avira"
    async with session_factory() as s:
        assert await free_items_svc.has_claimed(s, user.id) is True
        second = await free_items_svc.record_claim(s, user)
    assert second is None  # lifetime: one Avira ever, not one per day
    rows = (await session.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1


# ---------------------------------------------------------------- handler

async def test_avira_card_has_claim_button_no_link(session, session_factory, fake_state):
    """Loophole fix: the pre-claim card must NOT show the trial link
    — only the claim button. Nobody gets the link without claiming."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 902, "carder", "Carder")
    cb = FakeCallback("free:avira", user_id=902)
    await free_h.cb_free_avira(cb, db_user=user, lang="en", session_factory=session_factory)
    text, keyboard = cb.message.edited[0]
    assert "claim" in text.lower()  # the gating note tells them to claim first
    buttons = [b for row in keyboard.inline_keyboard for b in row]
    claimed = [b for b in buttons if b.callback_data == "free:avira:claimed"]
    assert len(claimed) == 1
    assert "Avira" in claimed[0].text
    url_buttons = [b for b in buttons if b.url]
    assert url_buttons == []  # no trial link before claiming


async def test_claim_tap_records_posts_proof_only_reveals_link(
    session, session_factory, fake_state, monkeypatch,
):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 903, "tapper", "Tapper")
    bot = FakeBot()
    cb = FakeCallback("free:avira:claimed", user_id=903, bot=bot)
    # The handler must never DM any admin — fail loudly if it tries.
    async def _no_admin_dm(*args, **kwargs):
        raise AssertionError("admin DM must not be sent for an Avira claim")
    monkeypatch.setattr(free_h, "notify_admins", _no_admin_dm)
    monkeypatch.setattr(free_h, "notify_admins_with_photo", _no_admin_dm)

    await free_h.cb_free_avira_claimed(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    text, keyboard = cb.message.edited[0]
    assert "Done!" in text
    assert "already claimed" not in text.lower()
    assert "Accept and install" in text  # the link message detail is shown
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert len(url_buttons) == 1  # the trial link, revealed by claiming
    assert url_buttons[0].url == "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"
    rows = (await session.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1
    assert rows[0].user_id == user.id
    assert len(bot.sent_messages) == 1
    chat_id, post = bot.sent_messages[0]
    assert chat_id == PROOF_GROUP
    assert chat_id != MAIN_GROUP
    assert "Free Item Claimed" in post
    assert "AVIRA-1" in post
    assert "T••• (903••••••)" in post


async def test_second_tap_shows_link_no_post_no_second_row(
    session, session_factory, fake_state,
):
    """Repeat tap: the user already claimed once — the link is shown
    again (so a lost link can be retrieved), but no new claim row
    and no new group post."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 904, "twice", "Twice")
    bot = FakeBot()
    cb1 = FakeCallback("free:avira:claimed", user_id=904, bot=bot)
    await free_h.cb_free_avira_claimed(
        cb1, db_user=user, lang="en", session_factory=session_factory,
    )
    assert len(bot.sent_messages) == 1
    cb2 = FakeCallback("free:avira:claimed", user_id=904, bot=bot)
    await free_h.cb_free_avira_claimed(
        cb2, db_user=user, lang="en", session_factory=session_factory,
    )
    text, keyboard = cb2.message.edited[0]
    assert "already claimed" in text.lower()
    assert "Accept and install" in text  # the link is still delivered
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert len(url_buttons) == 1
    assert url_buttons[0].url == "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"
    assert len(bot.sent_messages) == 1  # no second post
    rows = (await session.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1


async def test_claim_post_failure_still_confirms_and_records(
    session, session_factory, fake_state,
):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 905, "unlucky", "Unlucky")
    bot = FakeBot(fail=True)
    cb = FakeCallback("free:avira:claimed", user_id=905, bot=bot)
    await free_h.cb_free_avira_claimed(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    text, keyboard = cb.message.edited[0]
    assert "Done!" in text  # confirmation shown even though the post failed
    assert "Accept and install" in text  # the link is still revealed
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert len(url_buttons) == 1
    rows = (await session.execute(select(FreeClaim))).scalars().all()
    assert len(rows) == 1
    assert bot.sent_messages == []


async def test_legacy_claim_button_opens_card_without_claim(
    session, session_factory, fake_state,
):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 906, "legacy", "Legacy")
    cb = FakeCallback("free:avira:claim", user_id=906)
    await free_h.cb_free_avira_claim_legacy(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    text, keyboard = cb.message.edited[0]
    assert "Accept and install" in text
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert url_buttons == []  # the gated card shows no link either
    rows = (await session.execute(select(FreeClaim))).scalars().all()
    assert rows == []
