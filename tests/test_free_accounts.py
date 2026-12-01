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
        approved = await free_acct_svc.approve_request(s, req.id, 8502501681)
        assert approved.status == "approved"
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.approve_request(s, req.id, 8502501681)
        with pytest.raises(AlreadyProcessedError):
            await free_acct_svc.reject_request(s, req.id, 8502501681)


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
