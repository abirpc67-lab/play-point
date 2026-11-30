"""PLAY POINT — ledger wallet service.

Money rules (enforced here, nowhere else):
- Decimal only; float is rejected by :func:`app.utils.to_decimal`.
- Every balance change writes an immutable ledger row first; the cached
  wallet balances are updated in the SAME transaction, so they can never
  drift from the ledger.
- Deposits credit the wallet ONLY when an admin approves them.
- Withdrawals debit the wallet ONLY at approval time.
- Sell payouts sit in ``pending_balance`` until an admin approves the sell,
  then move to available exactly once. Rejection releases the pending hold.
- A refund is a REVERSING ledger entry; the original entry is never edited.
  One refund per original transaction.
- Double approve / double reject / double refund are refused.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select

from app.models import (
    DepositRequest,
    Transaction,
    User,
    Wallet,
    WalletLedger,
    WithdrawalRequest,
)
from app.security import AlreadyProcessedError, ValidationError
from app.services.users import InsufficientFundsError
from app.utils import (
    generate_transaction_id,
    money_str,
    to_decimal,
    utcnow,
)

# Ledger kinds that move the AVAILABLE balance.
AVAILABLE_KINDS = {"deposit", "withdrawal", "sell_credit", "refund", "adjustment"}


async def get_or_create_wallet(session, user_id: int) -> Wallet:
    result = await session.execute(select(Wallet).where(Wallet.user_id == user_id))
    wallet = result.scalar_one_or_none()
    if wallet is None:
        wallet = Wallet(user_id=user_id)
        session.add(wallet)
        await session.flush()
    return wallet


async def _ledger_entry(
    session,
    wallet: Wallet,
    *,
    entry_type: str,  # credit | debit
    amount: Decimal,
    kind: str,
    reference_type: str | None = None,
    reference_id: int | None = None,
    reason: str | None = None,
    available_delta: Decimal = Decimal("0"),
    pending_delta: Decimal = Decimal("0"),
) -> WalletLedger:
    amount = to_decimal(amount)
    if amount <= 0:
        raise ValidationError("amount must be positive")
    new_available = wallet.available_balance + available_delta
    new_pending = wallet.pending_balance + pending_delta
    if new_available < 0:
        raise InsufficientFundsError("insufficient available balance")
    if new_pending < 0:
        raise InsufficientFundsError("insufficient pending balance")
    entry = WalletLedger(
        wallet_id=wallet.id,
        transaction_id=generate_transaction_id(),
        entry_type=entry_type,
        amount=amount,
        balance_after=new_available,
        kind=kind,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
    )
    wallet.available_balance = new_available
    wallet.pending_balance = new_pending
    session.add(entry)
    await session.flush()
    return entry


async def wallet_summary(session, user_id: int) -> dict:
    wallet = await get_or_create_wallet(session, user_id)
    result = await session.execute(
        select(
            WalletLedger.entry_type,
            func.coalesce(func.sum(WalletLedger.amount), 0),
        )
        .where(WalletLedger.wallet_id == wallet.id)
        .where(WalletLedger.kind.in_(AVAILABLE_KINDS))
        .group_by(WalletLedger.entry_type)
    )
    totals = {row[0]: Decimal(str(row[1])) for row in result.all()}
    return {
        "available": wallet.available_balance,
        "pending": wallet.pending_balance,
        "total_credits": totals.get("credit", Decimal("0")),
        "total_debits": totals.get("debit", Decimal("0")),
        "available_str": money_str(wallet.available_balance),
        "pending_str": money_str(wallet.pending_balance),
    }


async def approve_deposit(
    session, deposit_id: int, admin_telegram_id: int
) -> tuple[DepositRequest, WalletLedger]:
    """Approve a deposit: money enters the wallet NOW, exactly once."""
    deposit = await session.get(DepositRequest, deposit_id)
    if deposit is None:
        raise ValidationError("deposit request not found")
    if deposit.status != "pending":
        raise AlreadyProcessedError(f"deposit already {deposit.status}")
    wallet = await get_or_create_wallet(session, deposit.user_id)
    entry = await _ledger_entry(
        session, wallet,
        entry_type="credit", amount=deposit.amount, kind="deposit",
        reference_type="deposit_request", reference_id=deposit.id,
        available_delta=to_decimal(deposit.amount),
    )
    txn = Transaction(
        transaction_id=generate_transaction_id(),
        user_id=deposit.user_id,
        kind="deposit",
        amount=deposit.amount,
        status="completed",
        wallet_ledger_id=entry.id,
    )
    session.add(txn)
    deposit.status = "approved"
    deposit.reviewed_by = admin_telegram_id
    deposit.reviewed_at = utcnow()
    await session.commit()
    return deposit, entry


async def reject_deposit(
    session, deposit_id: int, admin_telegram_id: int, note: str = ""
) -> DepositRequest:
    deposit = await session.get(DepositRequest, deposit_id)
    if deposit is None:
        raise ValidationError("deposit request not found")
    if deposit.status != "pending":
        raise AlreadyProcessedError(f"deposit already {deposit.status}")
    deposit.status = "rejected"
    deposit.reviewed_by = admin_telegram_id
    deposit.review_note = note
    deposit.reviewed_at = utcnow()
    await session.commit()
    return deposit


async def approve_withdrawal(
    session, withdrawal_id: int, admin_telegram_id: int
) -> tuple[WithdrawalRequest, WalletLedger]:
    """Approve a withdrawal: money leaves the wallet NOW (not before)."""
    withdrawal = await session.get(WithdrawalRequest, withdrawal_id)
    if withdrawal is None:
        raise ValidationError("withdrawal request not found")
    if withdrawal.status != "pending":
        raise AlreadyProcessedError(f"withdrawal already {withdrawal.status}")
    wallet = await get_or_create_wallet(session, withdrawal.user_id)
    if wallet.available_balance < withdrawal.amount:
        raise InsufficientFundsError("insufficient available balance")
    entry = await _ledger_entry(
        session, wallet,
        entry_type="debit", amount=withdrawal.amount, kind="withdrawal",
        reference_type="withdrawal_request", reference_id=withdrawal.id,
        available_delta=-to_decimal(withdrawal.amount),
    )
    txn = Transaction(
        transaction_id=generate_transaction_id(),
        user_id=withdrawal.user_id,
        kind="withdrawal",
        amount=withdrawal.amount,
        status="completed",
        wallet_ledger_id=entry.id,
    )
    session.add(txn)
    withdrawal.status = "approved"
    withdrawal.reviewed_by = admin_telegram_id
    withdrawal.reviewed_at = utcnow()
    await session.commit()
    return withdrawal, entry


async def reject_withdrawal(
    session, withdrawal_id: int, admin_telegram_id: int, note: str = ""
) -> WithdrawalRequest:
    withdrawal = await session.get(WithdrawalRequest, withdrawal_id)
    if withdrawal is None:
        raise ValidationError("withdrawal request not found")
    if withdrawal.status != "pending":
        raise AlreadyProcessedError(f"withdrawal already {withdrawal.status}")
    withdrawal.status = "rejected"
    withdrawal.reviewed_by = admin_telegram_id
    withdrawal.review_note = note
    withdrawal.reviewed_at = utcnow()
    await session.commit()
    return withdrawal


async def add_pending_sell(
    session, user_id: int, amount: Decimal, order_id: int, *, commit: bool = True
) -> WalletLedger:
    """A sell payout waits in pending until the admin approves the order."""
    wallet = await get_or_create_wallet(session, user_id)
    entry = await _ledger_entry(
        session, wallet,
        entry_type="credit", amount=amount, kind="sell_pending",
        reference_type="order", reference_id=order_id,
        pending_delta=to_decimal(amount),
    )
    if commit:
        await session.commit()
    return entry


async def release_pending_sell(
    session, user_id: int, amount: Decimal, order_id: int, *, commit: bool = True
) -> WalletLedger:
    """A rejected/cancelled sell releases its pending hold."""
    wallet = await get_or_create_wallet(session, user_id)
    entry = await _ledger_entry(
        session, wallet,
        entry_type="debit", amount=amount, kind="sell_release",
        reference_type="order", reference_id=order_id,
        pending_delta=-to_decimal(amount),
    )
    if commit:
        await session.commit()
    return entry


async def move_pending_to_available(
    session, user_id: int, amount: Decimal, order_id: int, *, commit: bool = True
) -> WalletLedger:
    """An approved sell pays out: pending -> available, exactly once."""
    wallet = await get_or_create_wallet(session, user_id)
    entry = await _ledger_entry(
        session, wallet,
        entry_type="credit", amount=amount, kind="sell_credit",
        reference_type="order", reference_id=order_id,
        available_delta=to_decimal(amount),
        pending_delta=-to_decimal(amount),
    )
    if commit:
        await session.commit()
    return entry


async def manual_adjust(
    session, admin_telegram_id: int, user_id: int, amount, reason: str
) -> WalletLedger:
    """Admin credit/debit with a MANDATORY reason. Amount may be negative."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("a reason is required for manual adjustments")
    if isinstance(amount, float):
        raise TypeError("float is not allowed for money")
    amount = to_decimal(amount)
    if amount == 0:
        raise ValidationError("adjustment amount cannot be zero")
    wallet = await get_or_create_wallet(session, user_id)
    entry = await _ledger_entry(
        session, wallet,
        entry_type="credit" if amount > 0 else "debit",
        amount=abs(amount), kind="adjustment",
        reference_type="admin", reference_id=admin_telegram_id,
        reason=reason,
        available_delta=amount,
    )
    await session.commit()
    return entry


async def refund_transaction(
    session, admin_telegram_id: int, transaction_id: str, reason: str
) -> WalletLedger:
    """Refund by REVERSING entry. The original entry is never edited.
    One refund per original transaction."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("a reason is required for refunds")
    result = await session.execute(
        select(Transaction).where(Transaction.transaction_id == transaction_id)
    )
    original = result.scalar_one_or_none()
    if original is None:
        raise ValidationError("transaction not found")
    if original.status != "completed":
        raise ValidationError("only completed transactions can be refunded")
    existing = await session.execute(
        select(WalletLedger).where(
            WalletLedger.kind == "refund",
            WalletLedger.reference_type == "transaction",
            WalletLedger.reference_id == original.id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise AlreadyProcessedError("this transaction was already refunded")

    wallet = await get_or_create_wallet(session, original.user_id)
    # Reverse the original direction.
    original_entry = None
    if original.wallet_ledger_id:
        original_entry = await session.get(WalletLedger, original.wallet_ledger_id)
    if original_entry is not None and original_entry.entry_type == "credit":
        entry_type, delta = "debit", -to_decimal(original.amount)
    else:
        entry_type, delta = "credit", to_decimal(original.amount)
    entry = await _ledger_entry(
        session, wallet,
        entry_type=entry_type, amount=original.amount, kind="refund",
        reference_type="transaction", reference_id=original.id,
        reason=f"Refund of {transaction_id}: {reason}",
        available_delta=delta,
    )
    session.add(Transaction(
        transaction_id=generate_transaction_id("RFD"),
        user_id=original.user_id,
        kind="refund",
        amount=original.amount,
        status="completed",
        order_id=original.order_id,
        wallet_ledger_id=entry.id,
    ))
    await session.commit()
    return entry


async def reconcile_wallet(session, user_id: int) -> dict:
    """Compare cached balances with a fresh sum of the immutable ledger."""
    wallet = await get_or_create_wallet(session, user_id)
    rows = await session.execute(
        select(WalletLedger.entry_type, WalletLedger.kind,
               func.coalesce(func.sum(WalletLedger.amount), 0))
        .where(WalletLedger.wallet_id == wallet.id)
        .group_by(WalletLedger.entry_type, WalletLedger.kind)
    )
    available = Decimal("0")
    pending = Decimal("0")
    for entry_type, kind, total in rows.all():
        total = Decimal(str(total))
        signed = total if entry_type == "credit" else -total
        if kind in AVAILABLE_KINDS:
            available += signed
        # Pending is a SEPARATE chain: sell_credit moves money out of
        # pending AND into available, so it must touch both sums.
        if kind == "sell_pending":
            pending += total
        elif kind == "sell_release":
            pending -= total
        elif kind == "sell_credit":
            pending -= total
    return {
        "cached_available": wallet.available_balance,
        "ledger_available": available,
        "available_ok": wallet.available_balance == available,
        "cached_pending": wallet.pending_balance,
        "ledger_pending": pending,
        "pending_ok": wallet.pending_balance == pending,
    }


async def list_ledger(
    session, user_id: int, limit: int = 20, offset: int = 0
) -> list[WalletLedger]:
    wallet = await get_or_create_wallet(session, user_id)
    result = await session.execute(
        select(WalletLedger)
        .where(WalletLedger.wallet_id == wallet.id)
        .order_by(WalletLedger.id.desc())
        .limit(limit).offset(offset)
    )
    return list(result.scalars().all())


async def list_transactions(
    session, user_id: int | None = None, limit: int = 20, offset: int = 0
) -> list[Transaction]:
    stmt = select(Transaction).order_by(Transaction.id.desc()).limit(limit).offset(offset)
    if user_id is not None:
        stmt = stmt.where(Transaction.user_id == user_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


def user_display(user: User) -> str:
    return user.username or user.first_name or f"user_{user.telegram_id}"
