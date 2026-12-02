"""PLAY POINT — security helpers.

- Input validation (lengths, references, quantities).
- Per-user rate limiting (in-memory token bucket).
- Secrets are never logged: :func:`mask_secret` for any log line.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import defaultdict

REFERENCE_RE = re.compile(r"^[A-Za-z0-9]{8,10}$")
# Google Play Order ID: GPA. + 4-4-4-5 digits, e.g. GPA.3319-7263-7600-09485
# (shown in Play Store → Payments & subscriptions → Budget & history).
GPA_ORDER_ID_RE = re.compile(r"^GPA\.\d{4}-\d{4}-\d{4}-\d{5}$")
# Email shape shared by the free-account flow and guided buy.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TEXT_MAX = 1000


class ValidationError(ValueError):
    pass


class RateLimitExceeded(Exception):
    pass


class AlreadyProcessedError(Exception):
    """The record was already approved/rejected — a second action is refused."""


class NotFoundError(Exception):
    pass


class PermissionDeniedError(Exception):
    pass


class SuspendedError(Exception):
    pass


def validate_text(value: str, *, field: str = "text", max_len: int = TEXT_MAX) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationError(f"{field} is required")
    if len(value) > max_len:
        raise ValidationError(f"{field} is too long (max {max_len} characters)")
    return value


def validate_reference(value: str) -> str:
    """bKash/Nagad transaction ID: 8-10 letters+digits, with at least
    one letter and one digit. bKash uses 10 chars, Nagad uses 8 (owner
    order 30 Nov 22:12 — the old exactly-10 rule wrongly rejected real
    Nagad TrxIDs like '76EDB575'. The fake-ref guard stays: a
    letters-only string like 'ASDFJFJFF' is still rejected. The bot
    still cannot verify a payment actually happened; the admin checks
    bKash/Nagad before approving."""
    value = (value or "").strip()
    if (
        not REFERENCE_RE.match(value)
        or not any(c.isalpha() for c in value)
        or not any(c.isdigit() for c in value)
    ):
        raise ValidationError(
            "reference must be an 8-10 character transaction ID "
            "(letters and digits, at least one of each)"
        )
    return value


def validate_gpa_order_id(value: str) -> str:
    """Google Play Order ID for coupon cashback: GPA.####-####-####-#####.
    Anything else is a typo (or a TrxID pasted in the wrong box)."""
    value = (value or "").strip()
    if not GPA_ORDER_ID_RE.match(value):
        raise ValidationError(
            "order ID must look like GPA.1234-1234-1234-12345"
        )
    return value


def is_valid_email(value: str | None) -> bool:
    """Loose email check — same shape the free-account flow uses
    (something@something.tld). Guided buy asks for the buyer's Google
    email so the admin knows where to deliver the account."""
    return bool(value and _EMAIL_RE.match(value.strip()))


def mask_secret(value: str | None) -> str:
    """Mask a token/key for logs: show only first 4 + last 3 chars."""
    if not value:
        return "***MISSING***"
    value = str(value)
    if len(value) <= 10:
        return "***"
    return f"{value[:4]}...{value[-3:]}"


class RateLimiter:
    """Simple per-key token bucket. ``max_calls`` per ``window_seconds``."""

    def __init__(self, max_calls: int = 20, window_seconds: int = 60):
        self.max_calls = max_calls
        self.window = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def check(self, key: str) -> None:
        now = time.monotonic()
        async with self._lock:
            hits = [h for h in self._hits[key] if now - h < self.window]
            if len(hits) >= self.max_calls:
                raise RateLimitExceeded(f"rate limit for {key}")
            hits.append(now)
            self._hits[key] = hits


# One shared limiter for bot updates (30 calls / 60s per user is generous).
bot_limiter = RateLimiter(max_calls=30, window_seconds=60)
