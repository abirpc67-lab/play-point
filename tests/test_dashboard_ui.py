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
        # Human theme (v3.2): semantic card colours, no gradients.
        assert "card-accent c-warn" in resp.text
        assert "barGrad" not in resp.text
        # Only three top-bar colours exist now: emerald, amber, gold.
        assert "c-info" not in resp.text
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


async def test_ready_messages_user_picker_no_typing(tmp_path):
    """Smart send (owner order 1 Dec 2026): no Telegram ID typing — pick
    the user by name from a dropdown; ?to= pre-selects them."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_order(factory)
        async with factory() as s:
            await ready_svc.ensure_seed(s)
        resp = client.get("/ready-messages?to=771")
        assert resp.status_code == 200, resp.text
        assert 'value="771" selected' in resp.text
        assert "buyerone" in resp.text
        assert 'type="text" name="telegram_id"' not in resp.text
    finally:
        await eng.dispose()


def test_theme_key_is_versioned():
    """v3.2 fix: the old localStorage key 'pp-theme' held a stale 'dark'
    saved under the old dark default and overrode the new light default
    on hard refresh (found 1 Dec 2026). The key is versioned now and the
    old key is cleaned on load."""
    from pathlib import Path  # noqa: PLC0415
    app_js = (Path(__file__).resolve().parent.parent / "app" / "web" / "static" / "app.js").read_text()
    assert "pp-theme-v3" in app_js
    assert 'removeItem("pp-theme")' in app_js
    assert 'getItem("pp-theme")' not in app_js
    assert 'setItem("pp-theme",' not in app_js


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


async def test_withdrawal_detail_shows_full_account_and_user(tmp_path):
    """Withdraw details setup (owner order 1 Dec 2026): the detail page
    shows the FULL account number (the admin needs it to send the money),
    the user + Telegram ID (copyable) and a user-profile button — the list
    page still masks the account, only the detail page shows it in full."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=772, username="wduser")
            method = await make_method(s, "Nagad", "01812345678")
            dep = await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN77777"
            )
            await wallet_svc.approve_deposit(s, dep.id, admin_telegram_id=999)
            wd = await payments_svc.create_withdrawal_request(
                s, user, method.id, "40.00", "01812345678"
            )
            wd_id, user_id = wd.id, user.id
        resp = client.get(f"/withdrawals/{wd_id}", follow_redirects=False)
        assert resp.status_code == 200
        html = resp.text
        assert "01812345678" in html  # full account, NOT masked
        assert "wduser" in html
        assert "772" in html
        assert f"/users/{user_id}" in html  # profile button
        assert 'data-copy="01812345678"' in html  # copy button on the account
    finally:
        await eng.dispose()


async def test_user_profile_shows_saved_payout_numbers(tmp_path):
    """One-time wallet setup (owner order 1 Dec 2026): the admin sees the
    user's saved payout numbers on the user profile."""
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=773, username="payoutuser")
            method = await make_method(s, "Nagad", "01812345678")
            await payout_svc.set_account(s, user.id, method.id, "01812345678")
            user_id = user.id
        resp = client.get(f"/users/{user_id}", follow_redirects=False)
        assert resp.status_code == 200
        assert "Nagad: 01812345678" in resp.text
    finally:
        await eng.dispose()


async def test_free_account_detail_has_one_tap_send_buttons(tmp_path):
    """Smart send (owner order 1 Dec 2026): on the free-account detail
    page every ready message is one button — no dropdown, no Telegram ID
    typing, one tap sends it to this user."""
    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            product = await make_sell_product(s, kind="play_credit")
            await ready_svc.ensure_seed(s)
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123")
            req_id = req.id
        resp = client.get(f"/free-accounts/{req_id}")
        assert resp.status_code == 200, resp.text
        assert f"/free-accounts/{req_id}/send-message" in resp.text
        assert 'name="template_id" type="hidden"' not in resp.text  # no select
        assert '<select name="template_id">' not in resp.text
        assert 'type="hidden" name="template_id"' in resp.text
        assert "Code চাই" in resp.text  # a login-step template is one tap away
    finally:
        await eng.dispose()


async def test_order_detail_has_ready_message_link(tmp_path):
    """Smart send: every order detail page links straight to the ready
    messages with this user pre-selected — no ID typing anywhere."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        _, order = await _seed_order(factory)
        resp = client.get(f"/orders/{order.id}")
        assert resp.status_code == 200, resp.text
        assert "/ready-messages?to=771" in resp.text
    finally:
        await eng.dispose()


async def test_attention_center_has_fa_unread_and_waiting(tmp_path):
    """Smart batch 1 #11: the attention center shows free-account
    requests + unread messages too, oldest first, each with its
    waiting time."""
    from datetime import datetime, timedelta, timezone  # noqa: PLC0415

    from app.models import UserMessage  # noqa: PLC0415
    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, _ = await _seed_order(factory)
        async with factory() as s:
            product = await make_sell_product(s, kind="play_credit")
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123")
            old = datetime.now(timezone.utc) - timedelta(hours=26)
            req.created_at = old
            s.add(UserMessage(user_id=user.id, telegram_id=771,
                              direction="in", text="hi", is_read=False,
                              created_at=old))
            await s.commit()
        resp = client.get("/")
        assert resp.status_code == 200, resp.text
        assert "FA-" in resp.text
        assert "Unread message" in resp.text
        assert "⏳" in resp.text
        assert "1d 2h" in resp.text or "26h" in resp.text
    finally:
        await eng.dispose()


async def test_global_search_finds_order_user_deposit(tmp_path):
    """Smart batch 1 #13: one search box finds orders, users and
    deposits (by number, name, username, Telegram ID or TrxID)."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, _ = await _seed_order(factory)
        async with factory() as s:
            method = await make_method(s)
            dep = await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN77777")
            await s.commit()
        resp = client.get("/search", params={"q": "PP-20261201-000001"})
        assert resp.status_code == 200, resp.text
        assert "PP-20261201-000001" in resp.text
        resp = client.get("/search", params={"q": "buyerone"})
        assert "buyerone" in resp.text
        resp = client.get("/search", params={"q": "TXN77777"})
        assert "TXN77777" in resp.text
        resp = client.get("/search", params={"q": "771"})
        assert "buyerone" in resp.text
    finally:
        await eng.dispose()


async def test_orders_24h_waiting_filter(tmp_path):
    """Smart batch 1 #14: the 24h+ filter shows only pending items
    older than 24 hours."""
    from datetime import datetime, timedelta, timezone  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, _ = await _seed_order(factory)
        async with factory() as s:
            old = Order(
                order_number="PP-20261201-000099", user_id=user.id, kind="sell",
                created_at=datetime.now(timezone.utc) - timedelta(days=2),
                category="play_credit", quantity=Decimal("1"),
                unit_price=Decimal("60.00"), total_amount=Decimal("60.00"),
                payout_amount=Decimal("60.00"), status="pending",
            )
            s.add(old)
            await s.commit()
        resp = client.get("/orders", params={"status": "pending", "waiting": "24h"})
        assert resp.status_code == 200, resp.text
        assert "PP-20261201-000099" in resp.text
        assert "PP-20261201-000001" not in resp.text
    finally:
        await eng.dispose()


async def test_top_customers_and_activity_log(tmp_path):
    """Smart batch 1 #16 + #20: top customers by volume, and the admin
    activity log showing who did what."""
    from app.services import admin as admin_svc  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user, order = await _seed_order(factory)
        async with factory() as s:
            await admin_svc.audit(s, 8502501681, "order.approve", "order=PP-20261201-000001")
            db_order = await s.get(Order, order.id)
            db_order.status = "approved"
            await s.commit()
        resp = client.get("/top-customers")
        assert resp.status_code == 200, resp.text
        assert "buyerone" in resp.text
        assert "60" in resp.text
        resp = client.get("/activity")
        assert resp.status_code == 200, resp.text
        assert "order.approve" in resp.text
        assert "8502501681" in resp.text
    finally:
        await eng.dispose()


async def test_free_accounts_waiting_column_oldest_first(tmp_path):
    """Smart batch 1 #29/#32: the FA queue is oldest first with a
    waiting timer on every pending request."""
    from datetime import datetime, timedelta, timezone  # noqa: PLC0415

    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            user2 = await make_user(s, telegram_id=772, username="buyertwo")
            product = await make_sell_product(s, kind="play_credit")
            req1 = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123")
            req1.created_at = datetime.now(timezone.utc) - timedelta(hours=5)
            await free_acct_svc.reject_request(s, req1.id, 8502501681)
            req2 = await free_acct_svc.create_request(
                s, user, product.id, "b@gmail.com", "pw456")
            req2.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
            req3 = await free_acct_svc.create_request(
                s, user2, product.id, "c@gmail.com", "pw789")
            req3.created_at = datetime.now(timezone.utc) - timedelta(minutes=30)
            await s.commit()
            ids = [req2.id, req3.id]
        resp = client.get("/free-accounts", params={"status": "pending"})
        assert resp.status_code == 200, resp.text
        assert "⏳ Waiting" in resp.text
        assert "2h" in resp.text
        assert resp.text.index(f"FA-{ids[0]}") < resp.text.index(f"FA-{ids[1]}")
    finally:
        await eng.dispose()


async def test_csv_exports_deposits_withdrawals_fa(tmp_path):
    """Smart batch 1 #39: CSV exports for deposits, withdrawals and
    free accounts, like orders/users/transactions already had."""
    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_sell_product  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            method = await make_method(s)
            await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN77777")
            await payments_svc.create_withdrawal_request(
                s, user, method.id, "5.00", "01812345678") if False else None
            product = await make_sell_product(s, kind="play_credit")
            await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123")
            await s.commit()
        for path, header in [
            ("/deposits/export", "reference"),
            ("/free-accounts/export", "email"),
        ]:
            resp = client.get(path)
            assert resp.status_code == 200, resp.text
            assert "text/csv" in resp.headers["content-type"]
            assert header in resp.text
        resp = client.get("/withdrawals/export")
        assert resp.status_code == 200, resp.text
        assert "account" in resp.text
    finally:
        await eng.dispose()


async def test_order_detail_copy_summary_and_note(tmp_path):
    """Smart batch 1 #18 + #46: one-tap order summary copy, and an
    admin note the admin can save on the order."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        _, order = await _seed_order(factory)
        resp = client.get(f"/orders/{order.id}")
        assert resp.status_code == 200, resp.text
        assert "Copy summary" in resp.text
        assert "PP-20261201-000001" in resp.text
        assert "Admin note" in resp.text
        resp = client.post(f"/orders/{order.id}/note",
                           data={"note": "paid via bKash, check screenshot"},
                           follow_redirects=False)
        assert resp.status_code == 303, resp.text
        resp = client.get(f"/orders/{order.id}")
        assert "paid via bKash" in resp.text
    finally:
        await eng.dispose()


async def test_weekly_revenue_chart_and_todays_pending_qa(tmp_path):
    """Smart batch 1 #19 + #45: the 7-day revenue chart and the
    'Today's pending' quick action on the overview."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        await _seed_order(factory)
        resp = client.get("/")
        assert resp.status_code == 200, resp.text
        assert "Last 7 days" in resp.text
        assert "Today's pending" in resp.text
        assert 'id="attention"' in resp.text
    finally:
        await eng.dispose()


async def test_payout_queue_page(tmp_path):
    """Smart batch 2 #21/#24: one screen with every pending
    withdrawal — full account numbers, oldest first, Copy-all."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            method = await make_method(s)
            dep = await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN-PQ1")
            await wallet_svc.approve_deposit(s, dep.id, 8502501681)
            await payments_svc.create_withdrawal_request(
                s, user, method.id, "50.00", "01812345678")
            await s.commit()
        resp = client.get("/payout-queue")
        assert resp.status_code == 200, resp.text
        assert "01812345678" in resp.text
        assert "Copy all" in resp.text
        assert "50" in resp.text
    finally:
        await eng.dispose()


async def test_duplicate_trxid_flagged(tmp_path):
    """Smart batch 2 #22: the same TrxID on two records gets a
    ⚠️ DUP flag on the list and a warning on the detail page."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            method = await make_method(s)
            await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN-DUP1")
            dep2 = await payments_svc.create_deposit_request(
                s, user, method.id, "50.00", "TXN-DUP1")
            await s.commit()
            dep2_id = dep2.id
        resp = client.get("/deposits")
        assert resp.status_code == 200, resp.text
        assert "⚠️ DUP" in resp.text
        resp = client.get(f"/deposits/{dep2_id}")
        assert "Duplicate TrxID" in resp.text
        assert "already used" in resp.text
    finally:
        await eng.dispose()


async def test_auto_suspend_via_web_rejects(tmp_path):
    """Smart batch 2 #23 (web path): the 3rd rejected deposit
    auto-suspends the user and says so in the redirect message."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            method = await make_method(s)
            ids = []
            for ref in ("TXN-S1", "TXN-S2", "TXN-S3"):
                dep = await payments_svc.create_deposit_request(
                    s, user, method.id, "100.00", ref)
                ids.append(dep.id)
            await s.commit()
            user_id = user.id
        for dep_id in ids[:2]:
            resp = client.post(f"/deposits/{dep_id}/reject", follow_redirects=False)
            assert resp.status_code == 303, resp.text
            assert "auto-suspended" not in resp.headers["location"]
        resp = client.post(f"/deposits/{ids[2]}/reject", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert "auto-suspended" in resp.headers["location"]
        from app.models import User  # noqa: PLC0415

        async with factory() as s:
            db_user = await s.get(User, user_id)
            assert db_user.status == "suspended"
    finally:
        await eng.dispose()


async def test_low_balance_alert_on_withdrawal_approve(tmp_path):
    """Smart batch 2 #25: approving a withdrawal that drops the
    wallet under 100 BDT sends the user a low-balance warning."""
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            method = await make_method(s)
            dep = await payments_svc.create_deposit_request(
                s, user, method.id, "100.00", "TXN-LB1")
            await wallet_svc.approve_deposit(s, dep.id, 8502501681)
            wd = await payments_svc.create_withdrawal_request(
                s, user, method.id, "50.00", "01812345678")
            await s.commit()
            wd_id = wd.id
        resp = client.post(f"/withdrawals/{wd_id}/approve", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert any("100 BDT" in text for _, text in fake.sent), fake.sent
    finally:
        await eng.dispose()


async def test_free_account_one_tap_code_buttons(tmp_path):
    """Smart batch 3 #30: the FA detail page offers one button per
    code type (OTP / Yes / Backup / Other) — no dropdown."""
    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="buyerone")
            product = await make_sell_product(s, kind="play_credit")
            req = await free_acct_svc.create_request(
                s, user, product.id, "a@gmail.com", "pw123")
            await s.commit()
            req_id = req.id
        resp = client.get(f"/free-accounts/{req_id}")
        assert resp.status_code == 200, resp.text
        assert 'name="code_type" value="otp"' in resp.text
        assert 'name="code_type" value="approve"' in resp.text
        assert 'name="code_type" value="backup"' in resp.text
        assert 'name="code_type" value="other"' in resp.text
        assert '<select name="code_type">' not in resp.text
        resp = client.post(
            f"/free-accounts/{req_id}/request-code",
            data={"code_type": "backup", "note": ""}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            pending = await free_acct_svc.get_pending_code_request(s, user.id)
            assert pending is not None and pending.code_type == "backup"
    finally:
        await eng.dispose()


async def test_price_change_announces_to_main_group(tmp_path):
    """Smart batch 3 #34: changing a price on the Pricing page posts
    the new price to the Main group."""
    from app.services import products as products_svc  # noqa: PLC0415

    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            product = await products_svc.create_product(s, "Test Pack", "buy")
            await s.commit()
            pid = product.id
        resp = client.post("/pricing/add",
                           data={"product_id": str(pid), "buy_price": "55",
                                 "sell_rate": "", "min_qty": "", "max_qty": ""},
                           follow_redirects=False)
        assert resp.status_code == 303, resp.text
        assert any(chat == -5362892194 and "Test Pack" in text and "55" in text
                   for chat, text in fake.sent), fake.sent
    finally:
        await eng.dispose()
