"""Coupon cashback proof (owner order 2 Dec 2026) + simple dashboard
labels (Part 2) + Bangla/English toggle (Part 3).

Covers: GPA Order ID validation + duplicate rejection, the coupon
confirm -> GPA -> screenshot -> order flow (order created ONLY after
both proofs), approve credits the wallet at the coupon sell rate,
reject credits nothing, the coupon order detail page shows ALL details
simply (GPA Order ID, user name, payout, friendly status), the other
detail pages show user name + Telegram ID + friendly status, dates
render in Dhaka time, and the language toggle is present with a
dictionary covering the main nav labels.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.testclient import TestClient

from app.bot.handlers import sell as sell_h
from app.bot.handlers.sell import SellStates
from app.config import Settings
from app.database import Base
from app.models import Order
from app.security import ValidationError, validate_gpa_order_id
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import proofs as proofs_svc
from app.services import wallet as wallet_svc
from tests.conftest import make_method, make_user
from tests.test_bot_handlers import FakeCallback, FakeMessage, fake_state, make_coupon  # noqa: F401
from tests.test_payment_proofs import FakeBotMedia, _fake_photo  # noqa: F401

GPA_GOOD = "GPA.3319-7263-7600-09485"


# ---------------------------------------------------------------- GPA validation

def test_validate_gpa_order_id_accepts_real_format():
    assert validate_gpa_order_id(GPA_GOOD) == GPA_GOOD
    assert validate_gpa_order_id("  GPA.3301-1111-2222-00003 ") == "GPA.3301-1111-2222-00003"


@pytest.mark.parametrize("bad", [
    "GPA.3319-7263-7600-0948",      # too short
    "GPA.3319-7263-7600-094855",    # too long
    "gpa.3319-7263-7600-09485",     # lowercase prefix
    "GPA-3319-7263-7600-09485",     # dash instead of dot
    "76EDB575",                     # a TrxID, not a GPA ID
    "GPA.3319-7263-7600-0948A",     # letter in the digits
    "",
])
def test_validate_gpa_order_id_rejects_bad_format(bad):
    with pytest.raises(ValidationError):
        validate_gpa_order_id(bad)


async def test_reference_used_catches_duplicate_gpa(session, session_factory):
    """A GPA ID already on an order counts as used (same helper as TrxIDs)."""
    product = await make_coupon(session, "$1 Coupon", sell_rate="45.00")
    user = await make_user(session, telegram_id=701)
    order = await orders_svc.create_sell_order(
        session, user, "coupon", 1, product_id=product.id,
        payment_reference=GPA_GOOD,
    )
    assert order.payment_reference == GPA_GOOD
    async with session_factory() as s:
        assert await payments_svc.reference_used(s, GPA_GOOD) is True
        assert await payments_svc.reference_used(s, "gpa.3319-7263-7600-09485") is True
        assert await payments_svc.reference_used(s, "GPA.9999-9999-9999-99999") is False


# ---------------------------------------------------------------- coupon flow helpers

async def _coupon_in_confirm_state(session, session_factory, fake_state, telegram_id=702, rate="45.00"):
    """Drive a $1 coupon to the confirm screen; returns the user."""
    product = await make_coupon(session, "$1 Coupon", sell_rate=rate)
    user = await make_user(session, telegram_id=telegram_id)
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=telegram_id)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.data["category"] == "coupon"
    cb2 = FakeCallback("sell:confirm", user_id=telegram_id)
    await sell_h.cb_sell_confirm(
        cb2, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.state == SellStates.gpa_id
    assert "Google Play Order ID" in cb2.message.edited[0][0]
    return user


async def test_coupon_confirm_asks_gpa_not_order(session, session_factory, fake_state):
    user = await _coupon_in_confirm_state(session, session_factory, fake_state)
    rows = (await session.execute(select(Order))).scalars().all()
    assert rows == [], "no order may exist before the GPA ID + screenshot"


async def test_coupon_gpa_invalid_stays_in_state(session, session_factory, fake_state):
    await _coupon_in_confirm_state(session, session_factory, fake_state)
    msg = FakeMessage(text="76EDB575", user_id=702)
    await sell_h.msg_sell_gpa_id(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == SellStates.gpa_id
    assert "doesn't look like" in msg.sent[-1][0]
    assert "gpa_id" not in fake_state.data


async def test_coupon_gpa_duplicate_rejected(session, session_factory, fake_state):
    product = await make_coupon(session, "$1 Coupon", sell_rate="45.00")
    user = await make_user(session, telegram_id=703)
    await orders_svc.create_sell_order(
        session, user, "coupon", 1, product_id=product.id, payment_reference=GPA_GOOD,
    )
    await _coupon_in_confirm_state(session, session_factory, fake_state, telegram_id=704)
    msg = FakeMessage(text=GPA_GOOD, user_id=704)
    await sell_h.msg_sell_gpa_id(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == SellStates.gpa_id
    assert "already used" in msg.sent[-1][0]
    assert "gpa_id" not in fake_state.data


async def test_coupon_gpa_valid_moves_to_screenshot(session, session_factory, fake_state):
    await _coupon_in_confirm_state(session, session_factory, fake_state, telegram_id=705)
    msg = FakeMessage(text=GPA_GOOD, user_id=705)
    await sell_h.msg_sell_gpa_id(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == SellStates.screenshot
    assert fake_state.data["gpa_id"] == GPA_GOOD
    assert "screenshot" in msg.sent[-1][0].lower()
    assert "3 hours" in msg.sent[-1][0]


async def test_coupon_screenshot_text_reprompts_no_order(session, session_factory, fake_state, tmp_path, monkeypatch):
    await _coupon_in_confirm_state(session, session_factory, fake_state, telegram_id=706)
    fake_state.data["gpa_id"] = GPA_GOOD
    fake_state.state = SellStates.screenshot
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    msg = FakeMessage(text="here is my screenshot", user_id=706)
    await sell_h.msg_sell_screenshot(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert "screenshot" in msg.sent[-1][0].lower()
    assert "proof_tmp" not in fake_state.data
    assert (await session.execute(select(Order))).scalars().all() == []


async def test_coupon_full_flow_creates_order_with_gpa_and_photo(
    session, session_factory, fake_state, tmp_path, monkeypatch,
):
    """GPA + photo -> confirm -> order Pending with GPA ID + proof file,
    and the admin DM goes out WITH the photo."""
    user = await _coupon_in_confirm_state(session, session_factory, fake_state, telegram_id=707)
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    bot = FakeBotMedia()
    msg = FakeMessage(text=GPA_GOOD, user_id=707)
    await sell_h.msg_sell_gpa_id(msg, lang="en", state=fake_state, session_factory=session_factory)
    msg2 = FakeMessage(user_id=707)
    msg2.photo = [_fake_photo("coupon1")]
    msg2.bot = bot
    await sell_h.msg_sell_screenshot(msg2, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == SellStates.screenshot
    assert "Order ID: GPA.3319-7263-7600-09485" in msg2.sent[-1][0]
    assert "Payout: 45.00 BDT" in msg2.sent[-1][0]
    cb = FakeCallback("sell:confirm_proof", user_id=707, bot=bot)
    await sell_h.cb_sell_confirm_proof(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    order = (await session.execute(select(Order))).scalars().first()
    assert order is not None
    assert order.status == "pending"
    assert order.payment_reference == GPA_GOOD
    assert order.payment_proof_path == f"order_{order.id}.jpg"
    assert (tmp_path / f"order_{order.id}.jpg").is_file()
    assert not (tmp_path / "tmp_coupon1.jpg").exists()
    assert order.payout_amount == Decimal("45.00")
    assert "Sell order created" in cb.message.edited[0][0]
    assert bot.sent_photos, "admin was not DM'd with the screenshot"
    chat_id, photo, caption, markup = bot.sent_photos[0]
    assert "New coupon sell order" in caption
    assert GPA_GOOD in caption
    assert "$1 Coupon" in caption
    assert "45.00 BDT" in caption
    buttons = [b for row in markup.inline_keyboard for b in row]
    assert any(b.callback_data and b.callback_data.startswith("admin:ord:approve:") for b in buttons)


async def test_coupon_confirm_proof_without_proof_expires(session, session_factory, fake_state):
    """A stale Confirm tap after the state is gone fails gracefully."""
    fake_state.data = {"category": "coupon", "quantity": "1", "product_id": "1"}
    cb = FakeCallback("sell:confirm_proof", user_id=708)
    await sell_h.cb_sell_confirm_proof(
        cb, db_user=None, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "old session" in cb.message.edited[0][0].lower()


# ---------------------------------------------------------------- approve / reject money

async def test_coupon_approve_credits_wallet_at_sell_rate(session):
    product = await make_coupon(session, "$1 Coupon", sell_rate="45.00")
    user = await make_user(session, telegram_id=709)
    order = await orders_svc.create_sell_order(
        session, user, "coupon", 1, product_id=product.id, payment_reference=GPA_GOOD,
    )
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["pending"] == Decimal("45.00")
    assert summary["available"] == Decimal("0")
    await orders_svc.set_order_status(session, order.id, "approved", 999001)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("45.00")
    assert summary["pending"] == Decimal("0")


async def test_coupon_reject_credits_nothing(session):
    product = await make_coupon(session, "$1 Coupon", sell_rate="45.00")
    user = await make_user(session, telegram_id=710)
    order = await orders_svc.create_sell_order(
        session, user, "coupon", 1, product_id=product.id, payment_reference=GPA_GOOD,
    )
    await orders_svc.set_order_status(session, order.id, "rejected", 999001)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("0")
    assert summary["pending"] == Decimal("0")


# ---------------------------------------------------------------- Part 2: simple labels + Dhaka time

def test_fmt_shows_dhaka_time():
    from app.web.admin_app import _fmt, _status_text  # noqa: PLC0415
    dt = datetime(2026, 12, 2, 4, 30, tzinfo=timezone.utc)  # 10:30 Dhaka
    assert _fmt(dt) == "2026-12-02 10:30"
    assert _fmt(None) == "—"
    assert _status_text("pending") == "⏳ Pending — waiting for admin"
    assert _status_text("approved") == "✅ Approved"
    assert _status_text("rejected") == "❌ Rejected"
    assert _status_text("under_review") == "👀 Under review"


@pytest_asyncio.fixture
async def web_env(tmp_path, monkeypatch):
    """A real file DB + TestClient logged in as super admin 999001."""
    from app.web.admin_app import create_admin_app  # noqa: PLC0415
    db_path = tmp_path / "web.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(eng, expire_on_commit=False)
    async with factory() as s:
        await admin_svc.ensure_roles_exist(s)
        await admin_svc.bootstrap_super_admin(s, 999001)
    app = create_admin_app(factory, Settings())
    client = TestClient(app)
    resp = client.post("/login", data={"telegram_id": "999001"}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    yield client, factory, tmp_path
    await eng.dispose()


async def test_coupon_order_detail_shows_all_details_simply(web_env):
    """Coupon order detail: user name, GPA Order ID, payout, friendly
    status, waiting time, proof — one simple list (Part 2)."""
    client, factory, tmp_path = web_env
    async with factory() as s:
        product = await make_coupon(s, "$1 Coupon", sell_rate="45.00")
        method = await make_method(s)
        user = await make_user(s, telegram_id=711, username="couponfan")
        order = await orders_svc.create_sell_order(
            s, user, "coupon", 1, product_id=product.id, payment_reference=GPA_GOOD,
        )
        order.payment_proof_path = f"order_{order.id}.jpg"
        await s.commit()
    (tmp_path / f"order_{order.id}.jpg").write_bytes(b"fake-jpeg")
    page = client.get(f"/orders/{order.id}")
    assert page.status_code == 200
    text = page.text
    assert "🔢 GPA Order ID" in text
    assert GPA_GOOD in text
    assert "Test (@couponfan)" in text  # user first name + @username
    assert "711" in text  # Telegram ID
    assert "45.00 BDT" in text  # payout with BDT
    assert "⏳ Pending — waiting for admin" in text
    assert "⏳ Waiting" in text
    assert "Budget &amp; history screenshot" in text or "Budget & history screenshot" in text
    assert f"/proofs/order_{order.id}.jpg" in text
    assert 'class="copy-btn" data-copy="GPA.3319-7263-7600-09485"' in text
    # List page shows the friendly status too.
    assert "⏳ Pending — waiting for admin" in client.get("/orders").text


async def test_deposit_and_withdrawal_details_show_user_and_status(web_env):
    """Deposit detail: user name + Telegram ID (not the internal DB id),
    TrxID label, friendly status. Withdrawal detail: same treatment."""
    client, factory, _ = web_env
    async with factory() as s:
        method = await make_method(s)
        user = await make_user(s, telegram_id=712, username="depositor2")
        dep = await payments_svc.create_deposit_request(s, user, method.id, "500", "76EDB575")
        fund = await payments_svc.create_deposit_request(s, user, method.id, "200", "ZZ11YY22")
        await wallet_svc.approve_deposit(s, fund.id, 999001)
        wd = await payments_svc.create_withdrawal_request(s, user, method.id, "80", "01712345678")
        await s.commit()
    dep_page = client.get(f"/deposits/{dep.id}")
    assert dep_page.status_code == 200
    assert "Test (@depositor2)" in dep_page.text
    assert "712" in dep_page.text
    assert "🔢 TrxID" in dep_page.text
    assert "⏳ Pending — waiting for admin" in dep_page.text
    assert "User ID" not in dep_page.text  # internal DB id must not show
    assert "⏳ Waiting" in dep_page.text
    wd_page = client.get(f"/withdrawals/{wd.id}")
    assert wd_page.status_code == 200
    assert "Test (@depositor2)" in wd_page.text
    assert "⏳ Pending — waiting for admin" in wd_page.text
    # Lists show @username (not the internal id) + friendly status.
    assert "@depositor2" in client.get("/deposits").text
    assert "@depositor2" in client.get("/withdrawals").text


# ---------------------------------------------------------------- Part 3: language toggle

def test_lang_toggle_present_on_overview(web_env):
    client, _, _ = web_env
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="pp-lang-toggle"' in page.text
    assert "toggleLang()" in page.text
    assert "🌐 বাংলা" in page.text


def test_lang_dictionary_covers_main_nav_labels():
    import re  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415
    js = Path("app/web/static/app.js").read_text()
    assert '"pp-lang"' in js
    assert "toggleLang" in js
    assert "localStorage" in js
    for en, bn in [
        ("Overview", "ওভারভিউ"), ("Orders", "অর্ডার"), ("Wallet", "ওয়ালেট"),
        ("Deposits", "ডিপোজিট"), ("Withdrawals", "উইথড্র"),
        ("Free Accounts", "ফ্রি অ্যাকাউন্ট"), ("Messages", "মেসেজ"),
        ("Approve", "অ্যাপ্রুভ"), ("Reject", "রিজেক্ট"),
        ("⏳ Pending — waiting for admin", "⏳ পেন্ডিং — অ্যাডমিনের অপেক্ষায়"),
        ("🔢 GPA Order ID", "🔢 GPA অর্ডার আইডি"),
    ]:
        assert f'"{en}": "{bn}"' in js, f"missing i18n pair {en} -> {bn}"
    # No external translation service: the dictionary is local only.
    assert "translate.googleapis" not in js
    assert "api.mymemory" not in js
