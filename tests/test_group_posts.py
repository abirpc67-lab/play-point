"""Auto-post "Payment Successful" to the Payment Proof group on approval
(owner order: voice note 30 Nov 23:17, confirmed in chat 1 Dec 08:25).

Covers: the post text (order + deposit, Dhaka time, missing fields),
photo-with-caption when a proof exists, text-only fallback, and the
best-effort rule — a failed send never raises.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from aiogram.types import FSInputFile

from app.services import group_posts as group_posts_svc

PROOF_GROUP = -1006095775950  # PLAY POINT | Payment Proof (fallback default)


class FakeBot:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.sent_messages: list = []
        self.sent_photos: list = []

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fail:
            raise RuntimeError("telegram down")
        self.sent_messages.append((chat_id, text))

    async def send_photo(self, chat_id, photo, caption=None, reply_markup=None):
        if self.fail:
            raise RuntimeError("telegram down")
        self.sent_photos.append((chat_id, photo, caption))


# ---------------------------------------------------------------- text

def test_build_order_text():
    when = datetime(2026, 12, 1, 8, 15, tzinfo=timezone.utc)  # 14:15 Dhaka
    text = group_posts_svc.build_payment_success_text(
        "order", "PP-20261201-123456", Decimal("1250"),
        method_name="bKash", account_number="01326630510",
        reference="AB12CD34EF", when=when,
        buyer_name="Rahim", buyer_telegram_id=771,
        product_name="🇺🇸 USA Play Credit", quantity=Decimal("1.0000"),
    )
    assert "🎉 New Purchase" in text
    assert "👤 Buyer : R••• (771••••••)" in text
    assert "🛍️ Product : 🇺🇸 USA Play Credit" in text
    assert "📊 Qty : 1" in text
    assert "💰 Total : 1,250.00 BDT" in text
    assert "🔢 TrxID : AB12CD34EF" in text
    assert "🆔 Ref ID : PP-20261201-123456" in text
    assert "📅 Tuesday, 01 December 2026 at 02:15:00 PM" in text
    assert "—" not in text  # missing fields are omitted, never dashed
    assert "Method" not in text  # orders show product, not method


def test_build_deposit_text_missing_fields():
    text = group_posts_svc.build_payment_success_text("deposit", "#3", Decimal("100"))
    assert "💰 New Deposit" in text
    assert "👤 User : ••• (••••••)" in text
    assert "💰 Amount : 100.00 BDT" in text
    assert "🆔 Ref ID : #3" in text
    assert "—" not in text
    assert "Method" not in text
    assert "TrxID" not in text


def test_build_withdrawal_text_no_trxid():
    text = group_posts_svc.build_payment_success_text(
        "withdrawal", "#5", Decimal("500"),
        method_name="bKash", account_number="01712345678",
        buyer_name="Karim", buyer_telegram_id=772,
    )
    assert "✅ Withdrawal Approved" in text
    assert "👤 User : K••• (772••••••)" in text
    assert "💳 Method : bKash" in text
    assert "📱 Account : 017••••••678" in text
    assert "💰 Amount : 500.00 BDT" in text
    assert "🆔 Ref ID : #5" in text
    assert "TrxID" not in text


def test_payment_proof_group_default():
    assert group_posts_svc.payment_proof_group_id() == PROOF_GROUP


# ---------------------------------------------------------------- posting

async def test_post_withdrawal_text_only():
    bot = FakeBot()
    ok = await group_posts_svc.post_payment_success(
        bot, kind="withdrawal", ref="#5", amount=Decimal("500"),
        method_name="bKash", account_number="01712345678",
    )
    assert ok is True
    assert len(bot.sent_messages) == 1
    chat_id, text = bot.sent_messages[0]
    assert chat_id == PROOF_GROUP
    assert "Withdrawal Approved" in text
    assert "Ref ID : #5" in text
    assert bot.sent_photos == []


async def test_post_order_text_only_no_proof():
    bot = FakeBot()
    ok = await group_posts_svc.post_payment_success(
        bot, kind="order", ref="PP-20261201-123456", amount=Decimal("1250"),
        method_name="Nagad", account_number="01326630510", reference="XY98ZZ76AB",
    )
    assert ok is True
    assert len(bot.sent_messages) == 1
    assert bot.sent_messages[0][0] == PROOF_GROUP
    assert "New Purchase" in bot.sent_messages[0][1]
    assert "PP-20261201-123456" in bot.sent_messages[0][1]
    assert bot.sent_photos == []


async def test_post_deposit_with_photo(tmp_path):
    photo = tmp_path / "deposit_3.jpg"
    photo.write_bytes(b"fake-jpeg-bytes")
    bot = FakeBot()
    ok = await group_posts_svc.post_payment_success(
        bot, kind="deposit", ref="#3", amount=Decimal("100"),
        method_name="Nagad", account_number="01326630510",
        reference="AB12CD34EF", proof_path=str(photo),
    )
    assert ok is True
    assert bot.sent_messages == []
    assert len(bot.sent_photos) == 1
    chat_id, sent_photo, caption = bot.sent_photos[0]
    assert chat_id == PROOF_GROUP
    assert isinstance(sent_photo, FSInputFile)
    assert sent_photo.path == str(photo)
    assert "New Deposit" in caption
    assert "Ref ID : #3" in caption


async def test_post_missing_proof_file_falls_back_to_text(tmp_path):
    bot = FakeBot()
    ok = await group_posts_svc.post_payment_success(
        bot, kind="deposit", ref="#9", amount=Decimal("500"),
        proof_path=str(tmp_path / "deposit_9.jpg"),  # does not exist
    )
    assert ok is True
    assert len(bot.sent_messages) == 1
    assert bot.sent_photos == []


async def test_post_rejects_unsafe_proof_filename():
    bot = FakeBot()
    ok = await group_posts_svc.post_payment_success(
        bot, kind="order", ref="PP-1", amount=Decimal("10"),
        proof_path="../evil.jpg",
    )
    assert ok is True
    assert len(bot.sent_messages) == 1  # text-only, no photo
    assert bot.sent_photos == []


async def test_post_never_raises_when_telegram_down():
    bot = FakeBot(fail=True)
    ok = await group_posts_svc.post_payment_success(
        bot, kind="order", ref="PP-1", amount=Decimal("10"),
    )
    assert ok is False


async def test_post_no_bot_returns_false():
    ok = await group_posts_svc.post_payment_success(
        None, kind="order", ref="PP-1", amount=Decimal("10"),
    )
    assert ok is False


class FlakyBot(FakeBot):
    """Fails the first ``fail_times`` sends, then works."""

    def __init__(self, fail_times: int):
        super().__init__(fail=False)
        self.fail_times = fail_times
        self.attempts = 0

    async def send_message(self, chat_id, text, reply_markup=None):
        self.attempts += 1
        if self.attempts <= self.fail_times:
            raise RuntimeError("telegram down (transient)")
        self.sent_messages.append((chat_id, text))


async def test_post_retries_once_then_succeeds():
    bot = FlakyBot(fail_times=1)
    ok = await group_posts_svc.post_payment_success(
        bot, kind="deposit", ref="#1", amount=Decimal("8552"),
    )
    assert ok is True
    assert bot.attempts == 2
    assert len(bot.sent_messages) == 1
    assert bot.sent_messages[0][0] == PROOF_GROUP


async def test_post_retries_then_gives_up():
    bot = FlakyBot(fail_times=99)
    ok = await group_posts_svc.post_payment_success(
        bot, kind="deposit", ref="#1", amount=Decimal("8552"),
    )
    assert ok is False
    assert bot.attempts == 2
    assert bot.sent_messages == []
