"""PLAY POINT — saved payout numbers (one-time wallet setup).

Owner order 1 Dec 2026: the user saves their bKash / Nagad number ONCE
in the Wallet menu; at withdrawal time the bot uses the saved number
instead of asking again. One row per (user, payment method).
"""
from __future__ import annotations

from sqlalchemy import select

from app.models import PaymentMethod, UserPayoutAccount
from app.security import ValidationError


async def get_account(session, user_id: int, payment_method_id: int) -> UserPayoutAccount | None:
    stmt = select(UserPayoutAccount).where(
        UserPayoutAccount.user_id == user_id,
        UserPayoutAccount.payment_method_id == payment_method_id,
    )
    return (await session.execute(stmt)).scalars().first()


async def list_accounts(session, user_id: int) -> list[UserPayoutAccount]:
    stmt = (
        select(UserPayoutAccount)
        .where(UserPayoutAccount.user_id == user_id)
        .order_by(UserPayoutAccount.id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def set_account(
    session, user_id: int, payment_method_id: int, account_number: str
) -> UserPayoutAccount:
    """Save (or replace) the user's payout number for one method."""
    account_number = (account_number or "").strip()
    if len(account_number) < 5 or len(account_number) > 32:
        raise ValidationError("invalid account number")
    method = await session.get(PaymentMethod, payment_method_id)
    if method is None or not method.is_active:
        raise ValidationError("payment method not found or inactive")
    existing = await get_account(session, user_id, payment_method_id)
    if existing is not None:
        existing.account_number = account_number
        await session.commit()
        return existing
    row = UserPayoutAccount(
        user_id=user_id, payment_method_id=payment_method_id,
        account_number=account_number,
    )
    session.add(row)
    await session.commit()
    return row
