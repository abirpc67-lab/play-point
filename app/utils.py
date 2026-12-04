"""PLAY POINT — shared helpers.

Money: Decimal only. A ``float`` is rejected loudly — financial code must
never silently round a binary float into money.
IDs: human-readable unique order / transaction / receipt numbers.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

MONEY_QUANT = Decimal("0.0001")

DHAKA = ZoneInfo("Asia/Dhaka")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def dhaka_now() -> datetime:
    """Now in Asia/Dhaka — the timezone the user lives in. Reports
    and 'today' labels use this, never UTC (audit fix 4 Dec 2026)."""
    return datetime.now(DHAKA)


def to_decimal(value) -> Decimal:
    """Convert an int/str/Decimal to Decimal. ``float`` is rejected."""
    if isinstance(value, float):
        raise TypeError(
            "float is not allowed for money — use Decimal, int or str instead"
        )
    if isinstance(value, Decimal):
        return value.quantize(MONEY_QUANT)
    if isinstance(value, int):
        return Decimal(value).quantize(MONEY_QUANT)
    if isinstance(value, str):
        try:
            return Decimal(value).quantize(MONEY_QUANT)
        except InvalidOperation:
            raise ValueError(f"not a valid money amount: {value!r}") from None
    raise TypeError(f"unsupported money type: {type(value).__name__}")


def money_str(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{Decimal(value):,.2f}"


def qty_str(value: Decimal | str | None) -> str:
    """User-facing quantity: 200, 1000, 1.5 — never 200.0000."""
    if value is None:
        return "—"
    d = Decimal(value)
    if d == d.to_integral_value():
        return f"{int(d):,}"
    return format(d.normalize(), "f")


def _suffix(n: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(n))


def generate_order_number() -> str:
    return f"PP-{utcnow().strftime('%Y%m%d')}-{_suffix(6)}"


def generate_transaction_id(prefix: str = "TXN") -> str:
    return f"{prefix}-{utcnow().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def generate_receipt_number() -> str:
    return f"RCPT-{utcnow().strftime('%Y%m%d')}-{_suffix(6)}"


def mask_account(number: str | None) -> str:
    """Show only the last 3 characters of an account number."""
    if not number:
        return "—"
    number = str(number)
    if len(number) <= 3:
        return "*" * len(number)
    return "*" * (len(number) - 3) + number[-3:]


def is_valid_quantity(text: str) -> Decimal | None:
    if not re.fullmatch(r"\d+(\.\d{1,4})?", text.strip() or ""):
        return None
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    return value if value > 0 else None


def is_valid_amount(text: str) -> Decimal | None:
    return is_valid_quantity(text)
