"""PLAY POINT — saved payout numbers (one-time wallet setup).

Owner order 1 Dec 2026: the user saves their bKash / Nagad number ONCE
in the Wallet menu; at withdrawal time the bot uses the saved number
instead of asking again. One row per (user, payment method).
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.models import PaymentMethod, UserPayoutAccount
from app.security import ValidationError

# Bangladeshi mobile-money numbers: bKash / Nagad are 11 digits
# (01XXXXXXXXX), Rocket is 12 (01XXXXXXXXX + check digit).
_MFS_RE = re.compile(r"^01[3-9]\d{8}$")
_ROCKET_RE = re.compile(r"^01[3-9]\d{9}$")


def validate_account_number(method_name: str | None, account_number: str) -> None:
    """Raise ValidationError when the number cannot be a payout number
    for the method. Audit fix (4 Dec 2026): any 5–32 characters used
    to be accepted, so "abcde" could be saved as the payout number
    and the admin told to send money to it. bKash/Nagad take an
    11-digit 01XXXXXXXXX mobile number, Rocket a 12-digit one; other
    methods (bank etc.) keep the 5–32 character length check because
    their formats vary. Already-saved numbers are grandfathered —
    only new entries are validated."""
    account = (account_number or "").strip()
    name = (method_name or "").lower()
    if "rocket" in name:
        valid = bool(_ROCKET_RE.match(account))
    elif "bkash" in name or "nagad" in name:
        valid = bool(_MFS_RE.match(account))
    else:
        valid = 5 <= len(account) <= 32
    if not valid:
        raise ValidationError("invalid account number")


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
    method = await session.get(PaymentMethod, payment_method_id)
    if method is None or not method.is_active:
        raise ValidationError("payment method not found or inactive")
    validate_account_number(method.name, account_number)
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
