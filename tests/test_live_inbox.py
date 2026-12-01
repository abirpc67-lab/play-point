"""Live inbox (owner order 1 Dec 2026): user DMs visible LIVE on the website.

Covers: the logging middleware (private only, never bots/groups, never
breaks handling), the inbox service (conversations + unread + history +
live poll), and the dashboard pages + JSON endpoints.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from aiogram.types import Chat, Message, PhotoSize
from aiogram.types import User as TgUser

from app.bot.middlewares import MessageLogMiddleware
from app.services import messages as messages_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


def _msg(text=None, chat_type="private", user_id=771, is_bot=False, content_type="text"):
    """A real aiogram Message (the middleware checks isinstance)."""
    chat = Chat(id=user_id if chat_type == "private" else -100,
                type=chat_type, title="test")
    user = TgUser(id=user_id, username="buyerone", first_name="Rahim", is_bot=is_bot)
    kwargs = dict(message_id=1, date=datetime.now(timezone.utc), chat=chat, from_user=user)
    if text is not None:
        kwargs["text"] = text
    if content_type == "photo":
        kwargs["photo"] = [PhotoSize(file_id="x", file_unique_id="y", width=10, height=10)]
    return Message(**kwargs)


async def _handled(event, data):
    return "handled"


async def test_middleware_logs_private_text(session_factory):
    mw = MessageLogMiddleware(session_factory)
    result = await mw(_handled, _msg("hello, I want to buy"), {})
    assert result == "handled"
    async with session_factory() as s:
        convs = await messages_svc.list_conversations(s)
    assert len(convs) == 1
    assert convs[0]["telegram_id"] == 771
    assert convs[0]["last_text"] == "hello, I want to buy"
    assert convs[0]["unread"] == 1


async def test_middleware_skips_groups_and_bots(session_factory):
    mw = MessageLogMiddleware(session_factory)
    await mw(_handled, _msg("hi all", chat_type="group"), {})
    await mw(_handled, _msg("beep", user_id=999, is_bot=True), {})
    async with session_factory() as s:
        assert await messages_svc.list_conversations(s) == []


async def test_middleware_labels_photo_without_text(session_factory):
    mw = MessageLogMiddleware(session_factory)
    await mw(_handled, _msg(None, content_type="photo"), {})
    async with session_factory() as s:
        convs = await messages_svc.list_conversations(s)
    assert convs[0]["last_text"] == "📷 Photo"


async def test_middleware_never_breaks_handling():
    def broken_factory():
        raise RuntimeError("db down")

    mw = MessageLogMiddleware(broken_factory)
    result = await mw(_handled, _msg("hello"), {})
    assert result == "handled"


async def test_service_conversations_unread_and_history(session_factory):
    async with session_factory() as s:
        u1 = await make_user(s, telegram_id=771, username="buyerone")
        u2 = await make_user(s, telegram_id=772, username="sellertwo")
        await messages_svc.log_incoming(s, u1, "first")
        await messages_svc.log_incoming(s, u1, "second")
        await messages_svc.log_incoming(s, u2, "yo")
        convs = await messages_svc.list_conversations(s)
        assert [c["telegram_id"] for c in convs] == [772, 771]  # newest first
        assert convs[0]["unread"] == 1
        assert convs[1]["unread"] == 2
        assert convs[1]["last_text"] == "second"
        history = await messages_svc.list_user_messages(s, u1.id)
        assert [m.text for m in history] == ["first", "second"]
        new = await messages_svc.list_new_messages(s, u1.id, history[0].id)
        assert [m.text for m in new] == ["second"]
        await messages_svc.mark_read(s, u1.id)
        convs = await messages_svc.list_conversations(s)
        assert [c for c in convs if c["telegram_id"] == 771][0]["unread"] == 0


async def _seed_inbox(factory):
    async with factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        await messages_svc.log_incoming(s, user, "I want USA Play Credit")
        await s.commit()
        return user.id


async def test_web_inbox_and_detail(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user_id = await _seed_inbox(factory)
        resp = client.get("/messages")
        assert resp.status_code == 200, resp.text
        assert "buyerone" in resp.text
        assert "I want USA Play Credit" in resp.text
        assert "LIVE" in resp.text
        resp = client.get("/messages.json")
        assert resp.status_code == 200
        assert resp.json()["conversations"][0]["unread"] == 1
        resp = client.get(f"/messages/{user_id}")
        assert resp.status_code == 200, resp.text
        assert "I want USA Play Credit" in resp.text
        assert "chat-wrap" in resp.text
        # Opening the chat marks it read.
        resp = client.get("/messages.json")
        assert resp.json()["conversations"][0]["unread"] == 0
    finally:
        await eng.dispose()


async def test_web_detail_poll_returns_only_new(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user_id = await _seed_inbox(factory)
        resp = client.get(f"/messages/{user_id}.json", params={"after": 0})
        assert resp.status_code == 200
        msgs = resp.json()["messages"]
        assert len(msgs) == 1
        last_id = msgs[0]["id"]
        resp = client.get(f"/messages/{user_id}.json", params={"after": last_id})
        assert resp.json()["messages"] == []
        resp = client.get("/messages/999999")
        assert resp.status_code == 404
    finally:
        await eng.dispose()
