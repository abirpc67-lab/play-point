"""Dashboard UI v3 (owner order 1 Dec 2026): full A–Z redesign — Quick
Actions, live nav badges, CSV exports, filter chips, Telegram +
ready-message buttons on user profiles.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from app.models import Order
from app.services import ready_messages as ready_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


async def _seed_order(factory):
    async with factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        order = Order(
            order_number="PP-20261201-000001", user_id=user.id, kind="sell",
            created_at=datetime(2026, 12, 1, 10, 0),
            category="play_credit", quantity=Decimal("1"),
            unit_price=Decimal("60.00"), total_amount=Decimal("60.00"),
            payout_amount=Decimal("60.00"), status="pending",
        )
        s.add(order)
        await s.commit()
        return user, order


async def test_home_has_quick_actions_and_badges(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_order(factory)
        resp = client.get("/")
        assert resp.status_code == 200, resp.text
        assert "Quick Actions" in resp.text
        assert "Pending Orders" in resp.text
        assert "Ready Messages" in resp.text
        assert "Export CSV" in resp.text
        assert "View all pending" in resp.text
        # Bright theme (v3.1): stat cards carry their own vivid accent.
        assert "card-accent c-cyan" in resp.text
        assert "barGrad" in resp.text
        badges = client.get("/api/nav-badges")
        assert badges.status_code == 200
        assert badges.json().get("/orders") == 1
    finally:
        await eng.dispose()


async def test_exports_csv(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_order(factory)
        resp = client.get("/orders/export")
        assert resp.status_code == 200, resp.text
        assert "text/csv" in resp.headers["content-type"]
        assert "order_number,kind,category" in resp.text
        assert "PP-20261201-000001" in resp.text
        resp = client.get("/users/export")
        assert resp.status_code == 200, resp.text
        assert "telegram_id,username" in resp.text
        assert "771" in resp.text
        resp = client.get("/transactions/export")
        assert resp.status_code == 200, resp.text
        assert "transaction_id,user_id" in resp.text
    finally:
        await eng.dispose()


async def test_orders_filter_chips(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_order(factory)
        resp = client.get("/orders")
        assert resp.status_code == 200, resp.text
        assert "⏳ Pending" in resp.text
        assert "Export CSV" in resp.text
        resp = client.get("/orders?status=pending")
        assert "PP-20261201-000001" in resp.text
        resp = client.get("/orders?status=approved")
        assert "PP-20261201-000001" not in resp.text
    finally:
        await eng.dispose()


async def test_ready_messages_prefill_to(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            await ready_svc.ensure_seed(s)
        resp = client.get("/ready-messages?to=771")
        assert resp.status_code == 200, resp.text
        assert 'value="771"' in resp.text
    finally:
        await eng.dispose()


async def test_user_detail_has_telegram_and_ready_buttons(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, _ = await _seed_order(factory)
        resp = client.get(f"/users/{user.id}")
        assert resp.status_code == 200, resp.text
        assert "Open in Telegram" in resp.text
        assert "https://t.me/buyerone" in resp.text
        assert "/ready-messages?to=771" in resp.text
    finally:
        await eng.dispose()
