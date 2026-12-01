"""Orders: buy/sell/quick-sell, statuses, history, cancellations."""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import CancellationRequest, Order, OrderStatusHistory
from app.security import AlreadyProcessedError, ValidationError
from app.services import orders as orders_svc
from app.services import products as products_svc
from tests.conftest import make_buy_product, make_method, make_sell_product, make_user


async def test_buy_order_happy_path(session):
    user = await make_user(session, 301)
    product = await make_buy_product(session, "100 Points", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(
        session, user, product.id, "5", method.id, "PAYREF1"
    )
    assert order.order_number.startswith("PP-")
    assert order.status == "pending"
    assert order.total_amount == Decimal("50.00")
    assert order.unit_price == Decimal("10.00")
    history = (await session.execute(
        select(OrderStatusHistory).where(OrderStatusHistory.order_id == order.id)
    )).scalars().all()
    assert len(history) == 1 and history[0].new_status == "pending"


async def test_buy_order_without_price_fails(session):
    user = await make_user(session, 302)
    product = await products_svc.create_product(session, "No Price Pack", "buy")
    method = await make_method(session)
    with pytest.raises(ValidationError):
        await orders_svc.create_buy_order(session, user, product.id, "5", method.id, "REF")


async def test_buy_order_quantity_out_of_range(session):
    user = await make_user(session, 303)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    with pytest.raises(ValidationError):
        await orders_svc.create_buy_order(session, user, product.id, "5000", method.id, "REF")


async def test_duplicate_pending_buy_blocked(session):
    user = await make_user(session, 304)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    await orders_svc.create_buy_order(session, user, product.id, "5", method.id, "REF1")
    with pytest.raises(orders_svc.DuplicateOrderError):
        await orders_svc.create_buy_order(session, user, product.id, "5", method.id, "REF2")


async def test_sell_order_payout_and_pending(session):
    user = await make_user(session, 305)
    await make_sell_product(session, "play_credit", "8.00")
    order = await orders_svc.create_sell_order(session, user, "play_credit", "10")
    assert order.payout_amount == Decimal("80.00")
    assert order.status == "pending"


async def test_quick_sell_duplicate_blocked(session):
    user = await make_user(session, 306)
    await make_sell_product(session, "gpc", "9.00")
    await orders_svc.create_quick_sell(session, user, "gpc", "5")
    with pytest.raises(orders_svc.DuplicateOrderError):
        await orders_svc.create_quick_sell(session, user, "gpc", "5")


async def test_status_transition_writes_history(session):
    user = await make_user(session, 307)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    await orders_svc.set_order_status(session, order.id, "under_review", 999)
    await orders_svc.set_order_status(session, order.id, "approved", 999)
    await orders_svc.set_order_status(session, order.id, "completed", 999)
    history = (await session.execute(
        select(OrderStatusHistory)
        .where(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.id)
    )).scalars().all()
    assert [h.new_status for h in history] == ["pending", "under_review", "approved", "completed"]


async def test_terminal_order_cannot_change(session):
    user = await make_user(session, 308)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    await orders_svc.set_order_status(session, order.id, "completed", 999)
    with pytest.raises(AlreadyProcessedError):
        await orders_svc.set_order_status(session, order.id, "cancelled", 999)
    with pytest.raises(ValidationError):
        await orders_svc.set_order_status(session, order.id, "bogus", 999)


async def test_cancellation_one_per_order(session):
    user = await make_user(session, 309)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    req = await orders_svc.request_cancellation(session, user, order.id, "changed my mind")
    assert req.status == "pending"
    refreshed = await session.get(Order, order.id)
    assert refreshed.status == "cancellation_requested"
    with pytest.raises(orders_svc.DuplicateOrderError):
        await orders_svc.request_cancellation(session, user, order.id, "again")


async def test_cancellation_rejected_for_completed_order(session):
    user = await make_user(session, 310)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    await orders_svc.set_order_status(session, order.id, "completed", 999)
    with pytest.raises(ValidationError):
        await orders_svc.request_cancellation(session, user, order.id, "too late")


async def test_review_cancellation_approve_cancels_order(session):
    user = await make_user(session, 311)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    req = await orders_svc.request_cancellation(session, user, order.id, "no need")
    await orders_svc.review_cancellation(session, req.id, 999, approve=True)
    refreshed = await session.get(Order, order.id)
    assert refreshed.status == "cancelled"
    req2 = await session.get(CancellationRequest, req.id)
    assert req2.status == "approved"


async def test_search_orders(session):
    user = await make_user(session, 312)
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(session, user, product.id, "2", method.id, "REF")
    found = await orders_svc.search_orders(session, query=order.order_number)
    assert len(found) == 1
    found = await orders_svc.search_orders(session, status="completed")
    assert found == []
    mine = await orders_svc.list_user_orders(session, user.id)
    assert len(mine) == 1


async def test_fee_added_to_buy_and_deducted_from_sell(session):
    """Smart batch 2 #26: a transaction fee (default 0) is added to
    what the buyer pays and deducted from the seller's payout."""
    from app.services import admin as admin_svc  # noqa: PLC0415

    await admin_svc.set_setting(session, "fee_bdt", "5", "test fee")
    user = await make_user(session, 401)
    buy_product = await make_buy_product(session, "100 Points", "10.00")
    method = await make_method(session)
    buy = await orders_svc.create_buy_order(
        session, user, buy_product.id, "5", method.id, "PAYREF-FEE",
        fee=Decimal("5"),
    )
    assert buy.total_amount == Decimal("55.00")
    sell_product = await make_sell_product(session, "play_credit", "8.00")
    sell = await orders_svc.create_sell_order(
        session, user, "play_credit", "10", product_id=sell_product.id,
        fee=Decimal("5"),
    )
    assert sell.payout_amount == Decimal("75.00")


async def test_last_method_id_prefers_newest(session):
    """Smart batch 2 #27: the last used payment method is the newest
    deposit or withdrawal, whichever came last."""
    from app.bot.handlers.wallet import last_method_id  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415

    user = await make_user(session, 402)
    method_a = await make_method(session, name="bKash")
    method_b = await make_method(session, name="Nagad", number="01811111111")
    await payments_svc.create_deposit_request(
        session, user, method_a.id, "100.00", "TXN-A1")
    assert await last_method_id(session, user.id) == method_a.id
    from app.services import wallet as wallet_svc  # noqa: PLC0415

    dep = await payments_svc.create_deposit_request(
        session, user, method_a.id, "100.00", "TXN-A0")
    await wallet_svc.approve_deposit(session, dep.id, 8502501681)
    await payments_svc.create_withdrawal_request(
        session, user, method_b.id, "10.00", "01811111111")
    assert await last_method_id(session, user.id) == method_b.id
    await payments_svc.create_deposit_request(
        session, user, method_a.id, "50.00", "TXN-A2")
    assert await last_method_id(session, user.id) == method_a.id


async def test_auto_suspend_after_three_rejected_payments(session):
    """Smart batch 2 #23: 3 rejected payments auto-suspend the user;
    2 do not."""
    from app.services import admin as admin_svc  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415

    user = await make_user(session, 403)
    method = await make_method(session)
    for ref in ("TXN-R1", "TXN-R2"):
        dep = await payments_svc.create_deposit_request(
            session, user, method.id, "100.00", ref)
        await wallet_svc.reject_deposit(session, dep.id, 8502501681)
        assert await admin_svc.maybe_auto_suspend(session, user.id, 8502501681) is False
    dep = await payments_svc.create_deposit_request(
        session, user, method.id, "100.00", "TXN-R3")
    await wallet_svc.reject_deposit(session, dep.id, 8502501681)
    assert await admin_svc.maybe_auto_suspend(session, user.id, 8502501681) is True
    await session.refresh(user)
    assert user.status == "suspended"
