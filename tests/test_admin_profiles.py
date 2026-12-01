"""Order search + order detail + user profile (owner order 1 Dec 13:28).

The owner wants, from an order ID on the website: the product, A-Z
details, the user's details and the user's earlier buy/sell history —
and a full user profile with all of their data. Telegram gives no IP
address, so no IP is shown anywhere (the Bot API never sends one).
"""
from __future__ import annotations

from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from tests.conftest import make_buy_product, make_method, make_user
from tests.test_payment_proofs import _FakeBot, _web_client_with_bot


async def _setup_user_with_orders(factory):
    async with factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        method = await make_method(s)
        credit = await products_svc.create_product(s, "USA Play Credit", "play_credit")
        await products_svc.set_price(s, credit.id, sell_rate="60.00")
        sell = await orders_svc.create_sell_order(s, user, "play_credit", 1, credit.id)
        buy_product = await make_buy_product(s, buy_price="50.00")
        buy = await orders_svc.create_buy_order(s, user, buy_product.id, 1, method.id, "AB12CD34")
        dep = await payments_svc.create_deposit_request(s, user, method.id, "500", "REF771")
        # Approve the deposit first so the wallet holds funds for the
        # withdrawal below (withdrawals need an available balance).
        from app.services import wallet as wallet_svc

        await wallet_svc.approve_deposit(s, dep.id, 999001)
        wd = await payments_svc.create_withdrawal_request(s, user, method.id, "100", "01712345678")
        await s.commit()
        return user.id, sell, buy, dep, wd


async def test_order_detail_shows_product_user_and_history(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user_id, sell, buy, _dep, _wd = await _setup_user_with_orders(factory)
        resp = client.get(f"/orders/{sell.order_number}")
        assert resp.status_code == 200, resp.text
        assert "USA Play Credit" in resp.text
        assert "771" in resp.text  # Telegram ID
        assert "buyerone" in resp.text
        assert "60.00" in resp.text  # payout
        assert "User profile" in resp.text
        assert "Other orders by this user" in resp.text
        assert buy.order_number in resp.text  # the earlier buy order shows
        # No IP anywhere: Telegram never sends one.
        assert "IP address" not in resp.text
    finally:
        await eng.dispose()


async def test_user_detail_shows_full_profile(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        user_id, sell, buy, dep, wd = await _setup_user_with_orders(factory)
        resp = client.get(f"/users/{user_id}")
        assert resp.status_code == 200, resp.text
        assert "Total orders" in resp.text
        assert "Buy total" in resp.text
        assert "Sell payout total" in resp.text
        assert "50.00" in resp.text  # buy total
        assert "60.00" in resp.text  # sell payout
        assert "Wallet transactions" in resp.text
        assert "Deposits" in resp.text
        assert "REF771" in resp.text
        assert "Withdrawals" in resp.text
        assert sell.order_number in resp.text
        assert buy.order_number in resp.text
    finally:
        await eng.dispose()


async def test_orders_search_finds_by_order_number(tmp_path):
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        _user_id, sell, _buy, _dep, _wd = await _setup_user_with_orders(factory)
        resp = client.get("/orders", params={"q": sell.order_number})
        assert resp.status_code == 200, resp.text
        assert sell.order_number in resp.text
        resp = client.get("/orders", params={"q": "PP-20261201-999999"})
        assert resp.status_code == 200, resp.text
        assert sell.order_number not in resp.text
    finally:
        await eng.dispose()
