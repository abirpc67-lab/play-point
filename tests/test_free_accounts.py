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
        # Approved = the free attempt is USED forever (free-attempt
        # guard, owner order 4 Dec 2026) — the message says so now.
        with pytest.raises(ValidationError, match="already used your free attempt"):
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

# ------------------------------------------------------------------ Perks
# Play Points Perks (owner order 4 Dec 2026): optional 20 BDT one-time
# add-on in the free flow — offered after the password, before confirm.
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app.services import proofs as proofs_svc


def test_perks_fee_constant():
    """Perks is 20 BDT ONE-TIME (owner order 4 Dec 2026 — not weekly)."""
    assert free_acct_svc.PERKS_FEE_BDT == Decimal("20")


async def test_create_request_with_perks(session_factory):
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(
            s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
        assert req.status == "pending"
        assert req.perks_enabled is True
        assert req.perks_status == "pending"
        assert req.perks_fee_bdt == Decimal("20")
        assert req.perks_reference == "AB12CD34EF"
        assert req.perks_proof_path is None


async def test_create_request_with_perks_bad_reference(session_factory):
    """A bad Perks TrxID is refused like any payment reference."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        with pytest.raises(ValidationError, match="reference must be"):
            await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123", perks_reference="TOOLONG123456")
        with pytest.raises(ValidationError, match="reference must be"):
            await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123", perks_reference="ONLYLETTERS")


async def test_create_request_without_perks_defaults(session_factory):
    """No reference means no Perks — defaults stay off."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        assert req.perks_enabled is False
        assert req.perks_status == "none"
        assert req.perks_fee_bdt is None
        assert req.perks_reference is None


async def test_perks_status_on_approve(session_factory):
    """Approve verifies the Perks payment at the same step (owner
    order 4 Dec 2026) — a pending Perks payment is approved with the
    account."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(
            s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
        await free_acct_svc.mark_logged_out(s, req.id, 8502501681)
        approved = await free_acct_svc.approve_request(s, req.id, 8502501681)
        assert approved.status == "approved"
        assert approved.perks_status == "approved"


async def test_perks_status_on_reject(session_factory):
    """A bad Perks payment means the whole request is rejected — the
    Perks payment is rejected with it, and the user may retry."""
    user, product = await _seed(session_factory)
    async with session_factory() as s:
        req = await free_acct_svc.create_request(
            s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
        rejected = await free_acct_svc.reject_request(s, req.id, 8502501681)
        assert rejected.status == "rejected"
        assert rejected.perks_status == "rejected"
        # Rejected: a retry is allowed (one-free rule is pending/approved).
        req2 = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw123")
        assert req2.perks_enabled is False


def test_perks_proof_filename():
    assert proofs_svc.proof_filename("perks", 7) == "perks_7.jpg"
    assert proofs_svc.is_proof_filename("perks_7.jpg") is True
    assert proofs_svc.is_proof_filename("perks_7.png") is True
    assert proofs_svc.is_proof_filename("perks_7.exe") is False
    assert proofs_svc.is_proof_filename("../perks_7.jpg") is False
    assert proofs_svc.is_proof_filename("order_3.jpg") is True


def test_build_free_account_text_with_perks():
    """Group post: a paid Perks add-on shows the fee — never 'FREE'
    for a payment that actually happened."""
    text = group_posts_svc.build_free_account_text(
        ref="FA-3", country_name="🇺🇸 USA",
        buyer_name="Rahim", buyer_telegram_id=771,
        perks_fee_bdt=Decimal("20"),
    )
    assert "🎁 Perks : ON" in text
    assert "💰 Total : 20.00 BDT" in text
    assert "FREE" not in text


class _FakeCallbackMessage:
    def __init__(self, bot=None):
        self.bot = bot
        self.edited: list = []
        self.answers: list = []

    async def edit_text(self, text, reply_markup=None, **kwargs):
        self.edited.append((text, reply_markup))

    async def answer(self, text, reply_markup=None, **kwargs):
        self.answers.append((text, reply_markup))


class _FakeCallback:
    def __init__(self, data, bot=None):
        self.data = data
        self.bot = bot
        self.message = _FakeCallbackMessage(bot)
        self.answered: list = []
        self.from_user = SimpleNamespace(id=771, username="buyerone", first_name="Test")

    async def answer(self, text=None, show_alert=False, **kwargs):
        self.answered.append((text, show_alert))


class _FakeDownloadBot:
    """Fake bot that 'downloads' a photo by file_id and records DMs."""

    def __init__(self):
        self.downloaded: list = []
        self.sent_messages: list = []
        self.sent_photos: list = []

    async def download(self, file_id, destination=None, **kwargs):
        self.downloaded.append((file_id, destination))
        Path(destination).write_bytes(b"fake-jpg")

    async def send_message(self, chat_id, text, **kwargs):
        self.sent_messages.append((chat_id, text))

    async def send_photo(self, chat_id, photo, caption=None, **kwargs):
        self.sent_photos.append((chat_id, caption))


async def _perks_state(session_factory, **extra):
    """FSM state preloaded as if the user finished country + email +
    password in the free USA flow."""
    user, product = await _seed(session_factory)
    state = _FakeState()
    state.data = {
        "product_id": product.id,
        "product_name": "🇺🇸 USA Play Credit",
        "email": "a@gmail.com",
        "password": "pw123",
        **extra,
    }
    return user, product, state


async def test_perks_offer_after_password(session_factory):
    """Password saved -> Perks offer (step 4/৫), NOT straight to
    confirm. The password message is deleted, as before."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product = await _seed(session_factory)
    state = _FakeState()
    state.data = {"product_id": product.id, "product_name": "🇺🇸 USA",
                  "email": "a@gmail.com"}
    msg = _FakeCodeMessage("secretpw", None)
    await free_items_h.msg_free_pp_password(msg, "en", state)
    assert msg.deleted is True
    assert state.data.get("_state") == free_items_h.FreeAccountStates.perks
    assert any("Perks" in a for a in msg.answers)
    assert any("Step 4/5" in a for a in msg.answers)
    assert any("20.00" in a for a in msg.answers)


async def test_perks_off_goes_to_confirm(session_factory):
    """'Continue free' -> confirm summary, step 5/৫, Perks OFF."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product, state = await _perks_state(session_factory)
    cb = _FakeCallback("free:pp:perks:off")
    await free_items_h.cb_free_pp_perks_off(cb, "en", state)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.confirm
    assert len(cb.message.edited) == 1
    text = cb.message.edited[0][0]
    assert "Step 5/5" in text
    assert "Perks: ❌ OFF" in text
    assert "a@gmail.com" in text


async def test_perks_on_method_picker(session_factory):
    """Perks ON -> payment method picker for the 20 BDT fee."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    user, product, state = await _perks_state(session_factory)
    async with session_factory() as s:
        method = await make_method(s, "bKash", "01326630510")
        await s.commit()
        method_id = method.id
    cb = _FakeCallback("free:pp:perks:on")
    await free_items_h.cb_free_pp_perks_on(cb, "en", session_factory, state)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.perks_method
    assert len(cb.message.edited) == 1
    text, kb = cb.message.edited[0]
    assert "Step 4/5" in text
    assert "bKash" in str(kb.inline_keyboard)


async def test_perks_method_shows_send_money_card(session_factory):
    """Method picked -> Send Money card: 20.00 BDT, method + number."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    user, product, state = await _perks_state(session_factory)
    async with session_factory() as s:
        method = await make_method(s, "Nagad", "01326630510")
        await s.commit()
        method_id = method.id
    cb = _FakeCallback(f"free:pp:perks:m:{method_id}")
    await free_items_h.cb_free_pp_perks_method(cb, "en", session_factory, state)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.perks_reference
    assert state.data.get("perks_method_id") == method_id
    text = cb.message.edited[0][0]
    assert "20.00 BDT" in text
    assert "Nagad" in text
    assert "01326630510" in text


async def test_perks_reference_validation(session_factory):
    """TrxID validated like buy/deposit; invalid re-prompts, valid
    moves to the screenshot step."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product, state = await _perks_state(session_factory)
    state.data["perks_method_id"] = 1
    msg = _FakeCodeMessage("bad", None)
    await free_items_h.msg_free_pp_perks_reference(msg, "en", state, session_factory)
    assert state.data.get("_state") != free_items_h.FreeAccountStates.perks_screenshot
    assert any("Invalid reference" in a for a in msg.answers)
    msg2 = _FakeCodeMessage("AB12CD34EF", None)
    await free_items_h.msg_free_pp_perks_reference(msg2, "en", state, session_factory)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.perks_screenshot
    assert state.data.get("perks_reference") == "AB12CD34EF"
    assert any("screenshot" in a.lower() or "স্ক্রিনশট" in a for a in msg2.answers)


async def test_perks_screenshot_goes_to_confirm(session_factory):
    """Screenshot -> confirm summary shows Perks ON + TrxID."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product, state = await _perks_state(
        session_factory, perks_reference="AB12CD34EF", perks_method_id=1)
    state.data["_state"] = free_items_h.FreeAccountStates.perks_screenshot
    msg = _FakeCodeMessage("", None)
    msg.photo = [SimpleNamespace(file_id="FILE123", file_unique_id="u1")]
    await free_items_h.msg_free_pp_perks_screenshot(msg, "en", state)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.confirm
    assert state.data.get("perks_photo_file_id") == "FILE123"
    assert state.data.get("perks_enabled") is True
    text = msg.answers[0]
    assert "Perks: ✅ ON" in text
    assert "AB12CD34EF" in text
    assert "যাচাই বাকি" in text or "pending verification" in text


async def test_perks_screenshot_requires_photo(session_factory):
    """Text instead of a photo -> re-prompt, no confirm."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product, state = await _perks_state(
        session_factory, perks_reference="AB12CD34EF", perks_method_id=1)
    msg = _FakeCodeMessage("not a photo", None)
    msg.photo = None
    await free_items_h.msg_free_pp_perks_screenshot(msg, "en", state)
    assert state.data.get("_state") != free_items_h.FreeAccountStates.confirm
    assert any("screenshot" in a.lower() or "স্ক্রিনশট" in a for a in msg.answers)


async def test_perks_back_returns_to_offer(session_factory):
    """Back from a payment step -> Perks choice again, email +
    password kept, no request created."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    user, product, state = await _perks_state(
        session_factory, perks_reference="AB12CD34EF", perks_method_id=1)
    cb = _FakeCallback("free:pp:perks:back")
    await free_items_h.cb_free_pp_perks_back(cb, "en", state)
    assert state.data.get("_state") == free_items_h.FreeAccountStates.perks
    assert state.data.get("email") == "a@gmail.com"
    assert state.data.get("password") == "pw123"
    assert state.data.get("perks_reference") is None
    assert any("Perks" in t for t, _ in cb.message.edited)


async def test_confirm_with_perks_creates_request_and_proof(tmp_path, monkeypatch, session_factory):
    """Confirm with Perks ON: request created with perks fields, the
    screenshot downloaded as perks_<id>.jpg, admin DM carries the
    Perks line + TrxID with the photo attached."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    user, product, state = await _perks_state(
        session_factory, perks_enabled=True, perks_reference="AB12CD34EF",
        perks_photo_file_id="FILE123", perks_method_id=1)
    bot = _FakeDownloadBot()
    cb = _FakeCallback("free:pp:confirm", bot=bot)
    admin_texts = []
    admin_photos = []

    async def fake_notify(bot_, text, **kwargs):
        admin_texts.append(text)

    async def fake_notify_photo(bot_, photo_path, caption, **kwargs):
        admin_photos.append((str(photo_path), caption))

    monkeypatch.setattr(free_items_h, "notify_admins", fake_notify)
    monkeypatch.setattr(free_items_h, "notify_admins_with_photo", fake_notify_photo)
    await free_items_h.cb_free_pp_confirm(cb, user, "en", session_factory, state)
    assert state.cleared is True
    assert bot.downloaded == [("FILE123", tmp_path / "perks_1.jpg")]
    assert (tmp_path / "perks_1.jpg").exists()
    async with session_factory() as s:
        req = await free_acct_svc.get_request(s, 1)
        assert req is not None
        assert req.perks_enabled is True
        assert req.perks_status == "pending"
        assert req.perks_reference == "AB12CD34EF"
        assert req.perks_fee_bdt == Decimal("20")
        assert req.perks_proof_path == "perks_1.jpg"
    assert admin_texts == []
    assert len(admin_photos) == 1
    assert "Perks: ✅ ON" in admin_photos[0][1]
    assert "AB12CD34EF" in admin_photos[0][1]
    assert "perks_1.jpg" in admin_photos[0][0]


async def test_confirm_without_perks_unchanged(tmp_path, monkeypatch, session_factory):
    """Confirm with Perks OFF: plain request, no proof download, plain
    text admin DM with the Perks OFF line."""
    from app.bot.handlers import free_items as free_items_h  # noqa: PLC0415

    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    user, product, state = await _perks_state(session_factory, perks_enabled=False)
    bot = _FakeDownloadBot()
    cb = _FakeCallback("free:pp:confirm", bot=bot)
    admin_texts = []
    admin_photos = []

    async def fake_notify(bot_, text, **kwargs):
        admin_texts.append(text)

    async def fake_notify_photo(bot_, photo_path, caption, **kwargs):
        admin_photos.append((str(photo_path), caption))

    monkeypatch.setattr(free_items_h, "notify_admins", fake_notify)
    monkeypatch.setattr(free_items_h, "notify_admins_with_photo", fake_notify_photo)
    await free_items_h.cb_free_pp_confirm(cb, user, "en", session_factory, state)
    assert bot.downloaded == []
    assert admin_photos == []
    assert len(admin_texts) == 1
    assert "Perks: ❌ OFF" in admin_texts[0]
    async with session_factory() as s:
        req = await free_acct_svc.get_request(s, 1)
        assert req.perks_enabled is False
        assert req.perks_status == "none"


async def test_web_free_account_detail_shows_perks(tmp_path, monkeypatch):
    """Dashboard detail: Perks field + TrxID + proof photo + the
    'turn Perks ON during setup' reminder."""
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
            req.perks_proof_path = "perks_1.jpg"
            await s.commit()
            req_id = req.id
        (tmp_path / "perks_1.jpg").write_bytes(b"fake-jpg")
        resp = client.get(f"/free-accounts/{req_id}")
        assert resp.status_code == 200, resp.text
        assert "🎁 Perks" in resp.text
        assert "AB12CD34EF" in resp.text
        assert "20.00 BDT" in resp.text
        assert "যাচাই বাকি" in resp.text
        assert "/proofs/perks_1.jpg" in resp.text
        assert "Perks ON আছে" in resp.text
        resp = client.get("/proofs/perks_1.jpg")
        assert resp.status_code == 200
        assert resp.content == b"fake-jpg"
    finally:
        await eng.dispose()


async def test_web_free_account_approve_with_perks(tmp_path):
    """Approve with Perks: perks_status flips to approved, the user DM
    mentions Perks, and the group post shows the 20 BDT total."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
            await s.commit()
            req_id = req.id
        resp = client.post(f"/free-accounts/{req_id}/logged-out", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        resp = client.post(f"/free-accounts/{req_id}/approve", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            fresh = await free_acct_svc.get_request(s, req_id)
            assert fresh.status == "approved"
            assert fresh.perks_status == "approved"
        assert "and Perks" in fake.sent[0][1]
        assert "Perks : ON" in fake.sent[1][1]
        assert "20.00 BDT" in fake.sent[1][1]
    finally:
        await eng.dispose()


async def test_web_free_account_reject_with_reason(tmp_path):
    """Reject with a reason (e.g. bad Perks payment): the reason is
    stored, shown on the detail page, and told to the user."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, product = await _seed(factory)
        async with factory() as s:
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123", perks_reference="AB12CD34EF")
            await s.commit()
            req_id = req.id
        resp = client.post(
            f"/free-accounts/{req_id}/reject",
            data={"reason": "Perks payment ভুল"}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert len(fake.sent) == 1
        assert "Perks payment ভুল" in fake.sent[0][1]
        async with factory() as s:
            fresh = await free_acct_svc.get_request(s, req_id)
            assert fresh.status == "rejected"
            assert fresh.perks_status == "rejected"
            assert fresh.review_note == "Perks payment ভুল"
        resp = client.get(f"/free-accounts/{req_id}")
        assert resp.status_code == 200, resp.text
        assert "Perks payment ভুল" in resp.text
    finally:
        await eng.dispose()
