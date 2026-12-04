"""Live session view (owner order 1 Dec 2026): the Messages chat view
must feel like watching the user use the bot live — typed messages,
button taps and bot replies, all in one timeline.

Covers: tap logging (button text via the tapped keyboard, fallback to
callback data), bot-reply logging (LoggingBot, private chats only,
never breaks sending), the kind column + ensure helper, and the
dashboard rendering all three kinds distinctly.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from aiogram import Bot
from aiogram.types import (
    CallbackQuery,
    Chat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.types import User as TgUser

from app.bot.logging_bot import LoggingBot, _keyboard_labels
from app.bot.middlewares import MessageLogMiddleware
from app.services import messages as messages_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot

TOKEN = "123456:" + "A" * 35


def _msg_with_keyboard(chat_type="private", user_id=771):
    chat = Chat(id=user_id if chat_type == "private" else -100,
                type=chat_type, title="test")
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Buy", callback_data="buy:pkg:1")],
        [InlineKeyboardButton(text="💰 Wallet", callback_data="wallet:open")],
    ])
    return Message(message_id=1, date=datetime.now(timezone.utc), chat=chat,
                   from_user=TgUser(id=user_id, username="buyerone",
                                    first_name="Rahim", is_bot=False),
                   text="Choose:", reply_markup=markup)


def _tap(data, message=None, user_id=771, is_bot=False):
    return CallbackQuery(
        id="cb1",
        from_user=TgUser(id=user_id, username="buyerone", first_name="Rahim",
                         is_bot=is_bot),
        chat_instance="x",
        data=data,
        message=message if message is not None else _msg_with_keyboard(),
    )


async def _handled(event, data):
    return "handled"


async def test_middleware_logs_tap_with_button_text(session_factory):
    mw = MessageLogMiddleware(session_factory)
    result = await mw(_handled, _tap("buy:pkg:1"), {})
    assert result == "handled"
    async with session_factory() as s:
        rows = await messages_svc.list_user_messages(s, 1)
    assert len(rows) == 1
    assert rows[0].kind == "tap"
    assert rows[0].direction == "in"
    assert rows[0].text == "👆 Tapped: 🛒 Buy"
    assert rows[0].is_read is False


async def test_middleware_tap_falls_back_to_callback_data(session_factory):
    mw = MessageLogMiddleware(session_factory)
    # No button carries this callback_data — show the data itself.
    await mw(_handled, _tap("mystery:callback:that:is:very:long:indeed:0123456789"), {})
    async with session_factory() as s:
        rows = await messages_svc.list_user_messages(s, 1)
    assert rows[0].kind == "tap"
    assert rows[0].text.startswith("👆 Tapped: mystery:callback:that:is:very:long")
    assert len(rows[0].text) <= len("👆 Tapped: ") + 40


async def test_middleware_tap_skips_groups_bots_and_no_data(session_factory):
    mw = MessageLogMiddleware(session_factory)
    await mw(_handled, _tap("buy:pkg:1", message=_msg_with_keyboard("group")), {})
    await mw(_handled, _tap("buy:pkg:1", user_id=999, is_bot=True), {})
    await mw(_handled, _tap(None), {})
    async with session_factory() as s:
        assert await messages_svc.list_conversations(s) == []


async def test_middleware_tap_never_breaks_handling():
    def broken_factory():
        raise RuntimeError("db down")

    mw = MessageLogMiddleware(broken_factory)
    result = await mw(_handled, _tap("buy:pkg:1"), {})
    assert result == "handled"


def test_keyboard_labels_inline_and_reply():
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Buy", callback_data="b"),
         InlineKeyboardButton(text="Sell", callback_data="s")],
        [InlineKeyboardButton(text="Wallet", callback_data="w")],
    ])
    assert _keyboard_labels(markup) == ["Buy", "Sell", "Wallet"]
    assert _keyboard_labels(None) == []


async def test_logging_bot_sends_and_logs_reply(session_factory, monkeypatch):
    """send_message still sends, and logs a kind='bot' row with the
    keyboard labels appended."""
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")

    async def fake_send(self, chat_id, text, reply_markup=None, **kwargs):
        return SimpleNamespace(message_id=5, chat=SimpleNamespace(id=chat_id), text=text)

    monkeypatch.setattr(Bot, "send_message", fake_send)
    bot = LoggingBot(token=TOKEN, session_factory=session_factory)
    result = await bot.send_message(
        771, "Choose an option:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Buy", callback_data="b")],
            [InlineKeyboardButton(text="Sell", callback_data="s")],
        ]),
    )
    assert result.message_id == 5
    async with session_factory() as s:
        rows = await messages_svc.list_user_messages(s, user.id)
    assert len(rows) == 1
    assert rows[0].kind == "bot"
    assert rows[0].direction == "out"
    assert rows[0].is_read is True
    assert rows[0].text == "Choose an option:\n[Buy] [Sell]"


async def test_logging_bot_skips_groups_and_unknown_users(session_factory, monkeypatch):
    async def fake_send(self, chat_id, text, reply_markup=None, **kwargs):
        return SimpleNamespace(message_id=5)

    monkeypatch.setattr(Bot, "send_message", fake_send)
    bot = LoggingBot(token=TOKEN, session_factory=session_factory)
    await bot.send_message(-1006095775950, "group post, never logged")
    await bot.send_message(999999, "no such user in the db")
    async with session_factory() as s:
        assert await messages_svc.list_conversations(s) == []


async def test_logging_bot_never_breaks_sending(session_factory, monkeypatch):
    """A dead DB must not stop the bot from replying to the user."""
    def broken_factory():
        raise RuntimeError("db down")

    async def fake_send(self, chat_id, text, reply_markup=None, **kwargs):
        return SimpleNamespace(message_id=5)

    monkeypatch.setattr(Bot, "send_message", fake_send)
    bot = LoggingBot(token=TOKEN, session_factory=broken_factory)
    result = await bot.send_message(771, "still delivered")
    assert result.message_id == 5


async def test_logging_bot_logs_edits(session_factory, monkeypatch):
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")

    async def fake_edit(self, text, chat_id=None, message_id=None,
                        inline_message_id=None, reply_markup=None, **kwargs):
        return True

    monkeypatch.setattr(Bot, "edit_message_text", fake_edit)
    bot = LoggingBot(token=TOKEN, session_factory=session_factory)
    await bot.edit_message_text("New screen", chat_id=771, message_id=9)
    async with session_factory() as s:
        rows = await messages_svc.list_user_messages(s, user.id)
    assert len(rows) == 1
    assert rows[0].kind == "bot"
    assert rows[0].text == "New screen"


def test_create_bot_returns_logging_bot(session_factory):
    from app.bot import create_bot  # noqa: PLC0415
    from app.config import Settings  # noqa: PLC0415

    bot = create_bot(Settings(bot_token=TOKEN), session_factory)
    assert isinstance(bot, LoggingBot)
    assert isinstance(bot, Bot)


async def test_ensure_kind_column_adds_missing_column():
    """The Render-DB path: an existing user_messages table without the
    kind column gets it from ensure_user_message_kind_column(), and a
    second run is a no-op."""
    from sqlalchemy import text  # noqa: PLC0415
    from sqlalchemy.ext.asyncio import create_async_engine  # noqa: PLC0415
    from sqlalchemy.pool import StaticPool  # noqa: PLC0415

    from app.database import Base, ensure_user_message_kind_column  # noqa: PLC0415

    eng = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Simulate the pre-deploy Render DB: drop the kind column.
            await conn.execute(text("ALTER TABLE user_messages DROP COLUMN kind"))
            rows = await conn.execute(text("PRAGMA table_info(user_messages)"))
            assert "kind" not in {r[1] for r in rows}
        await ensure_user_message_kind_column(eng)
        async with eng.begin() as conn:
            rows = await conn.execute(text("PRAGMA table_info(user_messages)"))
            assert "kind" in {r[1] for r in rows}
        await ensure_user_message_kind_column(eng)  # idempotent
    finally:
        await eng.dispose()


async def _seed_session_view(factory):
    """One user with one row of each kind; returns the user id."""
    async with factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        await messages_svc.log_incoming(s, user, "I want USA Play Credit")
        await messages_svc.log_tap(s, user, "🛒 Buy")
        await messages_svc.log_outgoing(s, user, "Choose a country:\n[🇺🇸 USA] [🇬🇧 UK]")
        return user.id


async def test_web_chat_renders_all_three_kinds(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user_id = await _seed_session_view(factory)
        resp = client.get(f"/messages/{user_id}")
        assert resp.status_code == 200, resp.text
        assert "I want USA Play Credit" in resp.text
        assert "👆 Tapped: 🛒 Buy" in resp.text
        assert "🤖 PLAY POINT" in resp.text
        assert "chat-user" in resp.text
        assert "chat-bot" in resp.text
        assert "chat-tap" in resp.text
        resp = client.get(f"/messages/{user_id}.json?after=0")
        assert resp.status_code == 200
        kinds = [m["kind"] for m in resp.json()["messages"]]
        assert kinds == ["user", "tap", "bot"]
    finally:
        await eng.dispose()
