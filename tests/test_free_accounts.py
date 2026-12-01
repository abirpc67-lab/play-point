"""Free Play Points accounts (owner order 1 Dec 2026): one free account
per user, bot collects email+password, owner enables Play Points
himself, approve posts to BOTH groups (Main + Payment Proof).
"""
from __future__ import annotations

import pytest

from app.security import AlreadyProcessedError, ValidationError
from app.services import free_accounts as free_acct_svc
from app.services import group_posts as group_posts_svc
from tests.conftest import make_sell_product, make_user
from tests.test_group_posts import PROOF_GROUP, FakeBot as _GroupFakeBot
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot

MAIN_GROUP = -5362892194  # PLAY POINT | Main & Support (fallback default)


async def _seed(session_factory):
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        product = await make_sell_product(s, kind="play_credit")
        await s.commit()
        return user, product


async def test_create_and_one_free_rule(session_factory):
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        assert req.status == "pending"
        assert req.email == "a@gmail.com"
        with pytest.raises(ValidationError, match="already have"):
            await free_acct_svc.create_request(s, user, product.id, "b@gmail.com", "pw456")
        await free_acct_svc.reject_request(s, req.id, 8502501681)
        # Rejected: no free account was delivered, so a retry is allowed.
        req2 = await free_acct_svc.create_request(s, user, product.id, "b@gmail.com", "pw456")
        assert req2.status == "pending"
        await free_acct_svc.mark_logged_out(s, req2.id, 8502501681)
        await free_acct_svc.approve_request(s, req2.id, 8502501681)
        with pytest.raises(ValidationError, match="already have"):
            await free_acct_svc.create_request(s, user, product.id, "c@gmail.com", "pw789")


async def test_create_bad_email_and_empty_password(session_factory):
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        with pytest.raises(ValidationError, match="valid email"):
            await free_acct_svc.create_request(s, user, product.id, "not-an-email", "pw")
        with pytest.raises(ValidationError, match="password is required"):
            await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "  ")


async def test_approve_reject_transitions(session_factory):
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw")
        await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        approved = await free_acct_svc.approve_request(s, req.id, 8502501681)
        assert approved.status == "approved"
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.approve_request(s, req.id, 8502501681)
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.reject_request(s, req.id, 8502501681)


async def test_approve_blocked_until_logged_out(session_factory):
    """Approve opens only after the admin marks 'Logged out' (owner
    order 1 Dec 2026: login on his phone -> work -> logout -> approve)."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw")
        with pytest.raises(ValidationError, match="Logged out"):
            await free_acct_svc.approve_request(s, req.id, 8502501681)
        marked = await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        assert marked.logged_out is True
        assert marked.logged_out_at is not None
        approved = await free_acct_svc.approve_request(s, req.id, 8502501681)
        assert approved.status == "approved"
        # mark_logged_out on a decided request is refused.
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.mark_logged_out(s, req.id, 8502501681)


async def test_free_country_rule_usa_only(session_factory):
    """Owner order 1 Dec 2026: FREE is USA-only; other countries cost
    50 BDT via the matching Buy Play Points Account product."""
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_buy_product  # noqa: PLC0415
    async with session_factory() as s:
        usa = await products_svc.create_product(s, "🇺🇸 USA Play Credit", "play_credit")
        uk = await products_svc.create_product(s, "🇬🇧 UK Play Credit", "play_credit")
        assert free_acct_svc.is_free_country(usa) is True
        assert free_acct_svc.is_free_country(uk) is False
        assert free_acct_svc.country_label(usa) == "🇺🇸 USA"
        assert free_acct_svc.country_label(uk) == "🇬🇧 UK"
        buy_uk = await make_buy_product(s, "🇬🇧 UK Play Points Account", buy_price="50.00")
        found = await free_acct_svc.find_buy_account_product(s, uk)
        assert found is not None and found.id == buy_uk.id
        assert await free_acct_svc.find_buy_account_product(s, usa) is None


async def test_password_incorrect_flow(session_factory):
    """Owner order 1 Dec 2026: one wrong password costs the user
    nothing — the admin marks it (attempts counted), the bot auto-asks
    for a new one, the user sends it after resetting, approve unblocks."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "oldpw")
        marked = await free_acct_svc.mark_password_incorrect(s, req.id, 8502501681)
        assert marked.password_incorrect is True
        assert marked.password_attempts == 1
        assert marked.status == "pending"  # no penalty — still pending
        await free_acct_svc.mark_password_incorrect(s, req.id, 8502501681)
        assert (await free_acct_svc.get_request(s, req.id)).password_attempts == 2
        updated = await free_acct_svc.update_password(s, req.id, "newpw456")
        assert updated.password == "newpw456"
        assert updated.password_incorrect is False
        with pytest.raises(ValidationError, match="password is required"):
            await free_acct_svc.update_password(s, req.id, "   ")
        await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        await free_acct_svc.approve_request(s, req.id, 8502501681)
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.mark_password_incorrect(s, req.id, 8502501681)
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.update_password(s, req.id, "x")


async def test_code_request_submit_flow(session_factory):
    """Admin requests WHATEVER code Google wants; the user sends it."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw")
        # No code requested yet: nothing pending, submit refused.
        assert await free_acct_svc.get_pending_code_request(s, user.id) is None
        with pytest.raises(ValidationError, match="no code was requested"):
            await free_acct_svc.submit_code(s, req.id, "123456")
        with pytest.raises(ValidationError, match="unknown code type"):
            await free_acct_svc.request_code(s, req.id, 8502501681, "bogus")
        asked = await free_acct_svc.request_code(
            s, req.id, 8502501681, "approve", "tap Yes on your phone")
        assert asked.code_type == "approve"
        assert asked.code_note == "tap Yes on your phone"
        assert asked.code_requested_at is not None
        pending = await free_acct_svc.get_pending_code_request(s, user.id)
        assert pending is not None and pending.id == req.id
        with pytest.raises(ValidationError, match="code is required"):
            await free_acct_svc.submit_code(s, req.id, "   ")
        got = await free_acct_svc.submit_code(s, req.id, "yes-tapped")
        assert got.code_value == "yes-tapped"
        assert got.code_received_at is not None
        assert await free_acct_svc.get_pending_code_request(s, user.id) is None
        # A fresh request clears the old code (never show a stale one).
        asked2 = await free_acct_svc.request_code(s, req.id, 8502501681, "otp")
        assert asked2.code_type == "otp"
        assert asked2.code_value is None
        assert asked2.code_note is None


def test_build_free_account_text():
    text = group_posts_svc.build_free_account_text(
        ref="FA-3", country_name="🇺🇸 USA",
        buyer_name="Rahim", buyer_telegram_id=771,
    )
    assert "🎁 Free Play Points Account" in text
    assert "👤 User : R••• (771••••••)" in text
    assert "🛍️ Product : 🇺🇸 USA Play Points Account" in text
    assert "💰 Total : FREE" in text
    assert "🆔 Ref ID : FA-3" in text
    assert "📅 " in text
    assert "BDT" not in text
    assert "TrxID" not in text


async def test_post_free_account_goes_to_both_groups():
    bot = _GroupFakeBot()
    ok = await group_posts_svc.post_free_account_approved(
        bot, req_id=3, country_name="🇺🇸 USA",
        buyer_name="Rahim", buyer_telegram_id=771,
    )
    assert ok is True
    assert len(bot.sent_messages) == 2
    assert bot.sent_messages[0][0] == MAIN_GROUP
    assert bot.sent_messages[1][0] == PROOF_GROUP
    assert "Free Play Points Account" in bot.sent_messages[0][1]
    assert bot.sent_messages[0][1] == bot.sent_messages[1][1]  # same text


async def test_post_free_account_no_bot():
    assert await group_posts_svc.post_free_account_approved(
        None, req_id=1, country_name="USA") is False


async def test_web_free_accounts_approve_posts_both_groups(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
            await s.commit()
        resp = client.get("/free-accounts")
        assert resp.status_code == 200, resp.text
        assert "a@gmail.com" in resp.text
        resp = client.get(f"/free-accounts/{req.id}")
        assert resp.status_code == 200, resp.text
        assert "a@gmail.com" in resp.text
        assert "pw123" in resp.text  # admin needs the password to log in
        # Approve is blocked until the admin marks "Logged out".
        resp = client.post(f"/free-accounts/{req.id}/approve", follow_redirects=False)
        assert resp.status_code == 200, resp.text
        assert "Logged out" in resp.text
        resp = client.post(f"/free-accounts/{req.id}/logged-out", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        resp = client.post(f"/free-accounts/{req.id}/approve", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        # 1 user DM + 2 group posts (Main + Payment Proof).
        assert len(fake.sent) == 3
        assert fake.sent[0][0] == 771
        assert "ready" in fake.sent[0][1]
        assert fake.sent[1][0] == MAIN_GROUP
        assert fake.sent[2][0] == PROOF_GROUP
        assert "Free Play Points Account" in fake.sent[1][1]
    finally:
        await eng.dispose()


async def test_web_free_accounts_request_code(tmp_path):
    """Dashboard code form: any code type + note, user gets asked, the
    code shows on the detail page, then logout unlocks approve."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
            await s.commit()
        # Unknown code type is refused with an error page, not a 500.
        resp = client.post(
            f"/free-accounts/{req.id}/request-code",
            data={"code_type": "bogus", "note": ""}, follow_redirects=False)
        assert resp.status_code == 200, resp.text
        assert "unknown code type" in resp.text
        # Real request: 6-digit code + note; the user DM goes out
        # (the fake bot records it; reply_markup kwarg is swallowed).
        resp = client.post(
            f"/free-accounts/{req.id}/request-code",
            data={"code_type": "otp", "note": "Google 6 digit code"}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            pending = await free_acct_svc.get_pending_code_request(s, user.id)
            assert pending is not None and pending.code_type == "otp"
            assert pending.code_note == "Google 6 digit code"
            await free_acct_svc.submit_code(s, req.id, "482917")
        resp = client.get(f"/free-accounts/{req.id}")
        assert resp.status_code == 200, resp.text
        assert "482917" in resp.text  # received code is visible to the admin
        assert "Logged out" in resp.text
        resp = client.post(f"/free-accounts/{req.id}/logged-out", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        resp = client.post(f"/free-accounts/{req.id}/approve", follow_redirects=False)
        assert resp.status_code == 303, resp.text
    finally:
        await eng.dispose()


async def test_web_free_accounts_password_incorrect_and_send_message(tmp_path):
    """Dashboard 'Password ভুল' marks the request and the bot auto-asks
    the user for a new password; the detail page also sends ready
    messages to the user."""
    from app.services import ready_messages as ready_svc  # noqa: PLC0415
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
            await ready_svc.ensure_seed(s)
            template = (await ready_svc.list_active(s))[0]
            await s.commit()
        resp = client.post(f"/free-accounts/{req.id}/password-incorrect", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert len(fake.sent) == 1
        assert fake.sent[0][0] == 771
        assert "incorrect" in fake.sent[0][1]
        async with factory() as s:
            fresh = await free_acct_svc.get_request(s, req.id)
            assert fresh.password_incorrect is True
            assert fresh.password_attempts == 1
        resp = client.get(f"/free-accounts/{req.id}")
        assert resp.status_code == 200, resp.text
        assert "WRONG" in resp.text
        assert "Password ভুল" in resp.text
        assert "Ready message" in resp.text
        resp = client.post(
            f"/free-accounts/{req.id}/send-message",
            data={"template_id": template.id}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert len(fake.sent) == 2
        assert fake.sent[1][0] == 771
    finally:
        await eng.dispose()


async def test_web_ready_messages_page(tmp_path):
    """Ready Messages library: seeded texts listed, add works, send by
    Telegram ID works."""
    from app.services import ready_messages as ready_svc  # noqa: PLC0415
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            await ready_svc.ensure_seed(s)
        resp = client.get("/ready-messages")
        assert resp.status_code == 200, resp.text
        assert "Free Items" in resp.text
        assert "Password incorrect" in resp.text
        assert "Add new" in resp.text
        resp = client.post("/ready-messages/add", data={
            "key": "custom_hi", "category": "💬 General", "title": "Hi",
            "text_en": "Hello there", "text_bn": "হ্যালো"}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        resp = client.get("/ready-messages")
        assert "Hello there" in resp.text
        async with factory() as s:
            row = next(m for m in await ready_svc.list_all(s) if m.key == "custom_hi")
        resp = client.post(f"/ready-messages/{row.id}/send", data={"telegram_id": "771"}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert len(fake.sent) == 1
        assert fake.sent[0] == (771, "Hello there")
    finally:
        await eng.dispose()


async def test_web_free_accounts_reject(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
            await s.commit()
        resp = client.post(f"/free-accounts/{req.id}/reject", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert len(fake.sent) == 1  # only the user DM, no group post
        assert fake.sent[0][0] == 771
        assert "rejected" in fake.sent[0][1]
    finally:
        await eng.dispose()


class _FakeState:
    def __init__(self):
        self.data = {}
        self.cleared = False

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def set_state(self, state):
        self.data["_state"] = state

    async def clear(self):
        self.cleared = True
        self.data = {}


class _FakeCodeMessage:
    def __init__(self, text, bot):
        self.text = text
        self.bot = bot
        self.deleted = False
        self.answers: list[str] = []

    async def delete(self):
        self.deleted = True

    async def answer(self, text, **kwargs):
        self.answers.append(text)


async def test_auto_detect_code_from_plain_6_digit_message(session_factory):
    """Smart batch 3 #28: a plain 6-digit message from a user with a
    pending code request IS the code — no button tap needed."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw")
        await free_acct_svc.request_code(s, req.id, 8502501681, "otp")
        await s.commit()
        req_id = req.id
    fake_bot = _GroupFakeBot()
    msg = _FakeCodeMessage("482917", fake_bot)
    state = _FakeState()
    await free_items_h.msg_free_pp_code_auto(msg, user, "en", session_factory, state)
    assert msg.deleted is True
    assert state.cleared is True
    assert any("sent" in a.lower() or "পাঠানো" in a for a in msg.answers)
    async with session_factory() as s:
        req = await free_acct_svc.get_request(s, req_id)
        assert req.code_value == "482917"


async def test_auto_detect_ignores_code_without_pending_request(session_factory):
    """Smart batch 3 #28: a 6-digit message with NO pending code
    request is ignored — nothing is stored."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product = await _seed(session_factory)
    fake_bot = _GroupFakeBot()
    msg = _FakeCodeMessage("482917", fake_bot)
    state = _FakeState()
    await free_items_h.msg_free_pp_code_auto(msg, user, "en", session_factory, state)
    assert msg.deleted is False
    assert msg.answers == []
