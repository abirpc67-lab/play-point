"""PLAY POINT — payment methods, deposits and withdrawals.

There is NO automatic payment verification anywhere in this project.
Every deposit / withdrawal / order payment is verified by a human admin.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.models import (
    DepositRequest,
    Order,
    PaymentMethod,
    PaymentSubmission,
    User,
    WithdrawalRequest,
)
from app.security import ValidationError
from app.services.users import InsufficientFundsError, require_active
from app.services.wallet import get_or_create_wallet
from app.utils import to_decimal

MIN_WITHDRAWAL_BDT = Decimal("10")  # owner order 1 Dec 2026: minimum withdrawal 10 BDT
MIN_DEPOSIT_BDT = Decimal("10")  # owner order 4 Dec 2026: minimum deposit 10 BDT


async def reference_used(session, reference: str) -> bool:
    """Smart batch 4 #41 — has this TrxID already been used in a deposit
    or an order? A reused TrxID is almost always a typo or a fraud
    attempt. Case-insensitive exact match (TrxIDs are mixed-case)."""
    ref = (reference or "").strip()
    if not ref:
        return False
    dep = (await session.execute(
        select(DepositRequest.id).where(DepositRequest.payment_reference.ilike(ref)).limit(1)
    )).scalar_one_or_none()
    if dep is not None:
        return True
    order = (await session.execute(
        select(Order.id).where(Order.payment_reference.ilike(ref)).limit(1)
    )).scalar_one_or_none()
    return order is not None


async def list_payment_methods(session, active_only: bool = True) -> list[PaymentMethod]:
    stmt = select(PaymentMethod).order_by(PaymentMethod.sort_order, PaymentMethod.id)
    if active_only:
        stmt = stmt.where(PaymentMethod.is_active.is_(True))
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def create_payment_method(
    session, name: str, account_name: str | None = None,
    account_number: str | None = None, instructions: str | None = None,
) -> PaymentMethod:
    name = (name or "").strip()
    if not name:
        raise ValidationError("payment method name is required")
    method = PaymentMethod(
        name=name, account_name=account_name,
        account_number=account_number, instructions=instructions,
    )
    session.add(method)
    await session.commit()
    return method


async def create_deposit_request(
    session, user: User, payment_method_id: int, amount, reference: str,
    payment_proof_path: str | None = None,
) -> DepositRequest:
    await require_active(user)
    amount = to_decimal(amount)
    if amount <= 0:
        raise ValidationError("deposit amount must be positive")
    if amount < MIN_DEPOSIT_BDT:
        raise ValidationError("minimum deposit is 10 BDT")
    method = await session.get(PaymentMethod, payment_method_id)
    if method is None or not method.is_active:
        raise ValidationError("payment method not found or inactive")
    deposit = DepositRequest(
        user_id=user.id, payment_method_id=method.id,
        amount=amount, payment_reference=(reference or "").strip() or None,
        payment_proof_path=payment_proof_path,
    )
    session.add(deposit)
    session.add(PaymentSubmission(
        user_id=user.id, payment_method_id=method.id,
        reference=deposit.payment_reference, status="pending",
    ))
    await session.commit()
    return deposit


async def create_withdrawal_request(
    session, user: User, payment_method_id: int, amount, account_number: str
) -> WithdrawalRequest:
    await require_active(user)
    amount = to_decimal(amount)
    if amount <= 0:
        raise ValidationError("withdrawal amount must be positive")
    if amount < MIN_WITHDRAWAL_BDT:
        raise ValidationError("minimum withdrawal is 10 BDT")
    method = await session.get(PaymentMethod, payment_method_id)
    if method is None or not method.is_active:
        raise ValidationError("payment method not found or inactive")
    wallet = await get_or_create_wallet(session, user.id)
    if wallet.available_balance < amount:
        raise InsufficientFundsError("insufficient available balance")
    withdrawal = WithdrawalRequest(
        user_id=user.id, payment_method_id=method.id,
        amount=amount, account_number=(account_number or "").strip() or None,
    )
    session.add(withdrawal)
    await session.commit()
    return withdrawal
