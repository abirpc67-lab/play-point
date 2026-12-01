"""Broadcast to all users (owner order 1 Dec 2026): one message from the
dashboard reaches every active user as a bot DM in their own language.
"""
from __future__ import annotations

from sqlalchemy import select

from app.models import BroadcastLog
from app.services import broadcast as broadcast_svc
from app.services import users as users_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


class _FailOneBot(_FakeBot):
    def __init__(self, fail_for: int):
        super().__init__()
        self.fail_for = fail_for

    async def send_message(self, chat_id, text, **kwargs):
        if chat_id == self.fail_for:
            raise RuntimeError("blocked")
        self.sent.append((chat_id, text))


async def _make_users(session, session_factory):
    bn_user = await make_user(session, 701, "bnuser")
    en_user = await make_user(session, 702, "enuser")
    off_user = await make_user(session, 703, "offuser")
    await users_svc.set_language(session, bn_user, "bn")
    await users_svc.suspend_user(session, off_user.id, "test suspend")
    return bn_user, en_user, off_user


async def test_broadcast_sends_each_user_in_own_language(session, session_factory):
    bn_user, en_user, off_user = await _make_users(session, session_factory)
    bot = _FakeBot()
    sent, failed = await broadcast_svc.send_broadcast(
        bot, session_factory, "Hello!", "হ্যালো!"
    )
    assert (sent, failed) == (2, 0)
    by_id = {tid: text for tid, text in bot.sent}
    assert by_id[701] == "হ্যালো!"
    assert by_id[702] == "Hello!"
    assert 703 not in by_id  # suspended users are skipped


async def test_broadcast_one_failure_does_not_stop_the_rest(session, session_factory):
    bn_user, en_user, off_user = await _make_users(session, session_factory)
    bot = _FailOneBot(fail_for=701)
    sent, failed = await broadcast_svc.send_broadcast(
        bot, session_factory, "Hello!", "হ্যালো!"
    )
    assert (sent, failed) == (1, 1)
    assert bot.sent == [(702, "Hello!")]


async def test_run_broadcast_records_counts_on_log(session, session_factory):
    bn_user, en_user, off_user = await _make_users(session, session_factory)
    async with session_factory() as s:
        log = BroadcastLog(text_en="Hello!", text_bn="হ্যালো!",
                           status="sending", total_count=2, created_by=999001)
        s.add(log)
        await s.commit()
        log_id = log.id
    bot = _FakeBot()
    await broadcast_svc.run_broadcast(bot, session_factory, log_id, "Hello!", "হ্যালো!")
    async with session_factory() as s:
        saved = await s.get(BroadcastLog, log_id)
        assert saved.status == "done"
        assert saved.sent_count == 2
        assert saved.failed_count == 0


async def test_broadcast_page_and_send(tmp_path, session, session_factory, monkeypatch):
    """Web: page loads, POST creates a sending log row and redirects."""
    fake = _FakeBot()
    # The route spawns run_broadcast as a background task on the
    # TestClient portal loop — and that loop is parked once the response
    # returns, so the task's session can sit open holding a SQLite lock
    # while this test runs its own send below. The two writers racing
    # one SQLite file from two event loops fails the commit with
    # "database is locked" after the 5s busy timeout (~40% of runs).
    # Neutralise the route's task here; the real run_broadcast is
    # exercised directly below, exactly once (no double-send either).
    real_run_broadcast = broadcast_svc.run_broadcast

    async def _noop_run_broadcast(*args, **kwargs):
        return None

    monkeypatch.setattr(broadcast_svc, "run_broadcast", _noop_run_broadcast)
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            await _make_users(s, factory)
        resp = client.get("/broadcast")
        assert resp.status_code == 200, resp.text
        assert "Broadcast" in resp.text
        resp = client.post(
            "/broadcast/send",
            data={"text_en": "Big sale today!", "text_bn": "আজ বড় অফার!"},
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            rows = (await s.execute(select(BroadcastLog))).scalars().all()
            assert len(rows) == 1
            assert rows[0].status == "sending"
            # 2 test users + the bootstrapped super admin (999001) are active.
            assert rows[0].total_count == 3
            log_id = rows[0].id
        # Finish the send the way the background task would, then verify.
        # (The route's own background task was stubbed out above, so
        # this is the one and only send — exactly 3 DMs, no double-send.)
        monkeypatch.setattr(broadcast_svc, "run_broadcast", real_run_broadcast)
        await broadcast_svc.run_broadcast(
            fake, factory, log_id, "Big sale today!", "আজ বড় অফার!"
        )
        async with factory() as s:
            saved = await s.get(BroadcastLog, log_id)
            assert saved.status == "done"
            assert saved.sent_count == 3
        assert (701, "আজ বড় অফার!") in fake.sent
        assert (702, "Big sale today!") in fake.sent
        assert len(fake.sent) == 3
    finally:
        await eng.dispose()


async def test_broadcast_send_empty_is_rejected(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        resp = client.post(
            "/broadcast/send", data={"text_en": " ", "text_bn": ""},
            follow_redirects=False,
        )
        assert resp.status_code == 303, resp.text
        assert "error" in resp.headers["location"]
        async with factory() as s:
            rows = (await s.execute(select(BroadcastLog))).scalars().all()
            assert rows == []
        assert fake.sent == []
    finally:
        await eng.dispose()
