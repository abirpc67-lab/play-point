"""Wallet safety: deposits, withdrawals, adjustments, refunds, reconciliation."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.security import AlreadyProcessedError, ValidationError
from app.services import payments as payments_svc
from app.services import wallet as wallet_svc
from app.services.users import InsufficientFundsError
from tests.conftest import make_method, make_user


async def _deposit(session, user, amount="100.00"):
    method = await make_method(session)
    return await payments_svc.create_deposit_request(
        session, user, method.id, amount, "TXN12345"
    )


async def test_deposit_credits_only_on_approval(session):
    user = await make_user(session, 201)
    deposit = await _deposit(session, user, "100.00")
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == 0  # not credited yet

    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("100.00")
    assert summary["total_credits"] == Decimal("100.00")


async def test_double_deposit_approval_refused(session):
    user = await make_user(session, 202)
    deposit = await _deposit(session, user, "50.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    with pytest.raises(AlreadyProcessedError):
        await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("50.00")  # credited exactly once


async def test_reject_deposit_moves_no_money(session):
    user = await make_user(session, 203)
    deposit = await _deposit(session, user, "70.00")
    await wallet_svc.reject_deposit(session, deposit.id, 999, note="bad reference")
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == 0
    with pytest.raises(AlreadyProcessedError):
        await wallet_svc.reject_deposit(session, deposit.id, 999)


async def test_withdrawal_deducts_only_at_approval(session):
    user = await make_user(session, 204)
    deposit = await _deposit(session, user, "200.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    method = await make_method(session, "Nagad", "01812345678")
    wd = await payments_svc.create_withdrawal_request(
        session, user, method.id, "80.00", "01812345678"
    )
    # Requested but not yet deducted.
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("200.00")

    await wallet_svc.approve_withdrawal(session, wd.id, admin_telegram_id=999)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("120.00")
    assert summary["total_debits"] == Decimal("80.00")


async def test_withdrawal_more_than_balance_refused(session):
    user = await make_user(session, 205)
    deposit = await _deposit(session, user, "30.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    method = await make_method(session)
    with pytest.raises(InsufficientFundsError):
        await payments_svc.create_withdrawal_request(
            session, user, method.id, "31.00", "01712345678"
        )


async def test_double_withdrawal_approval_refused(session):
    user = await make_user(session, 206)
    deposit = await _deposit(session, user, "100.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    method = await make_method(session)
    wd = await payments_svc.create_withdrawal_request(
        session, user, method.id, "40.00", "01712345678"
    )
    await wallet_svc.approve_withdrawal(session, wd.id, admin_telegram_id=999)
    with pytest.raises(AlreadyProcessedError):
        await wallet_svc.approve_withdrawal(session, wd.id, admin_telegram_id=999)
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("60.00")


async def test_manual_adjust_requires_reason(session):
    user = await make_user(session, 207)
    with pytest.raises(ValidationError):
        await wallet_svc.manual_adjust(session, 999, user.id, "10.00", reason="")
    with pytest.raises(ValidationError):
        await wallet_svc.manual_adjust(session, 999, user.id, "0.00", reason="x")
    entry = await wallet_svc.manual_adjust(session, 999, user.id, "25.50", reason="goodwill")
    assert entry.kind == "adjustment"
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == Decimal("25.50")


async def test_float_money_is_rejected(session):
    user = await make_user(session, 208)
    with pytest.raises(TypeError):
        await wallet_svc.manual_adjust(session, 999, user.id, 10.5, reason="float test")
    with pytest.raises(TypeError):
        await payments_svc.create_deposit_request(
            session, user, (await make_method(session)).id, 10.5, "REF1"
        )


async def test_refund_is_reversing_entry_and_single(session):
    user = await make_user(session, 209)
    deposit = await _deposit(session, user, "90.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    txns = await wallet_svc.list_transactions(session, user.id)
    original = next(t for t in txns if t.kind == "deposit")
    await wallet_svc.refund_transaction(
        session, 999, original.transaction_id, reason="customer complaint"
    )
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == 0  # 90 credited, then 90 refunded
    with pytest.raises(AlreadyProcessedError):
        await wallet_svc.refund_transaction(
            session, 999, original.transaction_id, reason="again"
        )
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["available"] == 0  # still zero — no double refund


async def test_reconcile_matches_ledger(session):
    user = await make_user(session, 210)
    deposit = await _deposit(session, user, "150.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    method = await make_method(session)
    wd = await payments_svc.create_withdrawal_request(
        session, user, method.id, "50.00", "01712345678"
    )
    await wallet_svc.approve_withdrawal(session, wd.id, admin_telegram_id=999)
    result = await wallet_svc.reconcile_wallet(session, user.id)
    assert result["available_ok"] is True
    assert result["pending_ok"] is True
    assert result["ledger_available"] == Decimal("100.00")


async def test_sell_pending_then_approve_moves_to_available(session):
    from app.services import orders as orders_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    user = await make_user(session, 211)
    await make_sell_product(session, "play_credit", "8.00")
    order = await orders_svc.create_sell_order(session, user, "play_credit", "10")
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["pending"] == Decimal("80.00")
    assert summary["available"] == 0

    await orders_svc.set_order_status(session, order.id, "approved", 999, note="ok")
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["pending"] == 0
    assert summary["available"] == Decimal("80.00")
    result = await wallet_svc.reconcile_wallet(session, user.id)
    assert result["available_ok"] is True and result["pending_ok"] is True


async def test_sell_reject_releases_pending(session):
    from app.services import orders as orders_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415

    user = await make_user(session, 212)
    await make_sell_product(session, "gpc", "9.00")
    order = await orders_svc.create_sell_order(session, user, "gpc", "10")
    await orders_svc.set_order_status(session, order.id, "rejected", 999, note="bad")
    summary = await wallet_svc.wallet_summary(session, user.id)
    assert summary["pending"] == 0
    assert summary["available"] == 0


async def test_withdrawal_below_minimum_refused(session):
    """Minimum withdrawal 10 BDT (owner order 1 Dec 2026): the service
    refuses 5 BDT even when the balance covers it."""
    user = await make_user(session, 207)
    deposit = await _deposit(session, user, "100.00")
    await wallet_svc.approve_deposit(session, deposit.id, admin_telegram_id=999)
    method = await make_method(session)
    with pytest.raises(ValidationError):
        await payments_svc.create_withdrawal_request(
            session, user, method.id, "5.00", "01712345678"
        )
