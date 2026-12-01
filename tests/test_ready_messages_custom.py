"""Custom message send on the Ready Messages page (owner order 1 Dec 2026):
a free-typed message goes out exactly as written — no translation, no
template — to a user picked from the same name picker as the templates.
"""
from __future__ import annotations

from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


async def _seed_user(factory, tid=771):
    async with factory() as s:
        await make_user(s, telegram_id=tid, username="buyerone")
    return tid


async def test_custom_form_shown_on_ready_messages_page(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_user(factory)
        resp = client.get("/ready-messages")
        assert resp.status_code == 200, resp.text
        assert "✏️ Custom message" in resp.text
        assert 'action="/ready-messages/send-custom"' in resp.text
        assert 'name="text"' in resp.text
    finally:
        await eng.dispose()


async def test_custom_form_preselects_user_from_to_param(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_user(factory)
        resp = client.get("/ready-messages?to=771")
        assert resp.status_code == 200, resp.text
        assert 'value="771" selected' in resp.text
    finally:
        await eng.dispose()


async def test_send_custom_delivers_exact_text(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_user(factory)
        resp = client.post(
            "/ready-messages/send-custom",
            data={"telegram_id": "771", "text": "Hello custom 👋 — exact text"},
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.text
        assert "to=771" in resp.headers["location"]
        assert "msg=" in resp.headers["location"]
        assert (771, "Hello custom 👋 — exact text") in fake.sent
    finally:
        await eng.dispose()


async def test_send_custom_rejects_empty_text(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_user(factory)
        resp = client.post(
            "/ready-messages/send-custom",
            data={"telegram_id": "771", "text": "   "},
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.text
        assert "error" in resp.headers["location"]
        assert fake.sent == []
    finally:
        await eng.dispose()


async def test_send_custom_rejects_missing_user(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_user(factory)
        resp = client.post(
            "/ready-messages/send-custom",
            data={"telegram_id": "", "text": "hello"},
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.text
        assert "error" in resp.headers["location"]
        assert fake.sent == []
    finally:
        await eng.dispose()
