"""PLAY POINT — free Play Points account requests.

Owner order 1 Dec 2026: a user picks a country, gives a Google email +
password, and the owner enables Play Points for that account himself
(on his own phone) and approves the request from the dashboard. The bot
never logs in anywhere — it only collects the request and queues it.

One free account per user ("must be"): a new request is refused while
a pending or approved one exists for that user. A rejected request may
be retried — no free account was delivered.

Free-attempt guard (owner order 4 Dec 2026): an APPROVED request is
also recorded in the uniform FreeClaim table ("free_account") — one
free attempt per user, FOREVER. A user who removes/blocks the bot and
restarts gets no second chance: the Telegram user ID is stable, the
user row survives, and the FreeClaim row survives with it. A rejected
request is NOT recorded — the wrong-password retry stays open (one
mistyped password must never lock a user out forever).
"""
from __future__ import annotations

import re
from decimal import Decimal

from sqlalchemy import select

from app.models import FreeAccountRequest, Product
from app.security import AlreadyProcessedError, ValidationError, validate_reference
from app.services import free_claims as free_claims_svc
from app.utils import utcnow

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Owner order 1 Dec 2026: the FREE account is USA-only. Any other
# country costs 50 BDT — the Buy Play Points Account price.
FREE_COUNTRY = "USA"
PAID_ACCOUNT_PRICE_BDT = "50"

# Play Points Perks (owner order 4 Dec 2026): optional add-on in the
# free flow — 20 BDT ONE-TIME (not weekly), paid by TrxID + screenshot
# before confirm. The admin verifies the payment at the same approval
# step as the account.
PERKS_FEE_BDT = Decimal("20")
PERKS_STATUSES = ("none", "pending", "approved", "rejected")


def display_password(password: str | None) -> str:
    """Admin-facing password, display only — the stored value is NEVER
    changed here.

    Bug found 2 Dec 2026 (live check): FA-3's detail showed
    'Password:abdullah_0695' — the user typed the 'Password:' label
    into their password message, so the stored value literally starts
    with it. Strip one leading 'Password:' label (case-insensitive,
    optional spaces) so the admin copies the real password. A genuinely
    clean stored value passes through untouched."""
    if not password:
        return "—"
    text = password.strip()
    if text.lower().startswith("password:"):
        text = text[len("password:"):].strip()
    return text or "—"


def is_free_country(product) -> bool:
    """True only for the USA Play Credit product."""
    return FREE_COUNTRY in (getattr(product, "name", "") or "")


def country_label(product) -> str:
    """Button label without the ' Play Credit' suffix: '🇺🇸 USA'."""
    return (getattr(product, "name", "") or "").replace(" Play Credit", "")


async def find_buy_account_product(session, free_product) -> Product | None:
    """The Buy 'Play Points Account' product for the same country — the
    names share the '🇺🇸 USA' prefix (free: '🇺🇸 USA Play Credit',
    buy: '🇺🇸 USA Play Points Account')."""
    prefix = country_label(free_product)
    if not prefix:
        return None
    result = await session.execute(
        select(Product)
        .where(Product.kind == "buy")
        .where(Product.name.startswith(prefix))
        .limit(1)
    )
    return result.scalar_one_or_none()

# Code types the admin can request from the dashboard — WHATEVER code
# Google asks for during login (owner order 1 Dec 2026). The label is
# shown to the user so they know exactly what to send.
CODE_TYPES = {
    "otp": "6-digit verification code",
    "approve": "Tap Yes / Approve on your phone",
    "backup": "Backup code",
    "other": "Other code (see note)",
}


async def has_active_request(session, user_id: int) -> bool:
    """True when the user already has a pending or approved request."""
    result = await session.execute(
        select(FreeAccountRequest.id)
        .where(FreeAccountRequest.user_id == user_id)
        .where(FreeAccountRequest.status.in_(("pending", "approved")))
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def create_request(session, user, product_id: int, email: str, password: str,
                         perks_reference: str | None = None,
                         perks_fee_bdt: Decimal | None = None) -> FreeAccountRequest:
    """Create a pending request. Raises ValidationError on a bad email /
    empty password, or when the user already has an active request.

    Perks (owner order 4 Dec 2026): pass perks_reference (TrxID) to
    turn the optional Perks add-on ON — the reference is validated
    like any payment (8-10 letters+digits), the fee defaults to the
    20 BDT one-time Perks fee, and perks_status starts 'pending' until
    the admin verifies the payment at approval. No reference means no
    Perks (perks_status 'none')."""
    email = (email or "").strip()
    password = (password or "").strip()
    if not _EMAIL_RE.match(email):
        raise ValidationError("enter a valid email address")
    if not password:
        raise ValidationError("password is required")
    # Free-attempt guard (owner order 4 Dec 2026): a user who already
    # USED their one free attempt (approved before) can never create
    # another request — not even after removing/blocking the bot and
    # restarting. Checked here as the race backstop; the handler
    # shows the friendly message earlier, before email/password.
    if await free_claims_svc.has_used(
        session, user.id, free_claims_svc.FREE_ACCOUNT_ITEM_KEY
    ):
        raise ValidationError("you already used your free attempt once")
    if await has_active_request(session, user.id):
        raise ValidationError("you already have a free account request")
    perks_enabled = False
    perks_status = "none"
    perks_fee = None
    reference = (perks_reference or "").strip() or None
    if reference is not None:
        reference = validate_reference(reference)
        perks_enabled = True
        perks_status = "pending"
        perks_fee = Decimal(perks_fee_bdt) if perks_fee_bdt is not None else PERKS_FEE_BDT
    req = FreeAccountRequest(
        user_id=user.id, product_id=product_id, email=email, password=password,
        perks_enabled=perks_enabled, perks_fee_bdt=perks_fee,
        perks_reference=reference, perks_status=perks_status,
    )
    session.add(req)
    await session.commit()
    return req


async def get_request(session, req_id: int) -> FreeAccountRequest | None:
    return await session.get(FreeAccountRequest, req_id)


async def list_requests(session, status: str | None = None, limit: int = 100) -> list[FreeAccountRequest]:
    stmt = select(FreeAccountRequest).order_by(FreeAccountRequest.id.desc()).limit(limit)
    if status:
        stmt = stmt.where(FreeAccountRequest.status == status)
    return list((await session.execute(stmt)).scalars().all())


async def approve_request(session, req_id: int, reviewer_tid: int) -> FreeAccountRequest:
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    if not req.logged_out:
        raise ValidationError(
            "mark 'Logged out' first — approve opens only after you "
            "log out of the account on your phone"
        )
    req.status = "approved"
    # Perks (owner order 4 Dec 2026): the admin verifies the Perks
    # payment at this same approval step — a pending Perks payment is
    # approved together with the account.
    if req.perks_enabled and req.perks_status == "pending":
        req.perks_status = "approved"
    req.reviewed_by = reviewer_tid
    req.reviewed_at = utcnow()
    await session.commit()
    # Free-attempt guard (owner order 4 Dec 2026): approval IS the
    # moment the free attempt is used — record it now, forever. A
    # later remove/block + restart can never earn a second one. (A
    # rejected request is deliberately NOT recorded: no free account
    # was delivered, so the wrong-password retry stays open.)
    await free_claims_svc.mark_used(
        session, req.user_id, free_claims_svc.FREE_ACCOUNT_ITEM_KEY
    )
    return req


async def reject_request(session, req_id: int, reviewer_tid: int) -> FreeAccountRequest:
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    req.status = "rejected"
    # Perks (owner order 4 Dec 2026): a bad Perks payment means the
    # whole request is rejected — the Perks payment is rejected with
    # it, and the user may retry the free request.
    if req.perks_enabled and req.perks_status == "pending":
        req.perks_status = "rejected"
    req.reviewed_by = reviewer_tid
    req.reviewed_at = utcnow()
    await session.commit()
    return req


async def request_code(
    session, req_id: int, reviewer_tid: int, code_type: str, note: str = "",
) -> FreeAccountRequest:
    """Admin asks the user for WHATEVER code Google wants (otp / approve /
    backup / other + a free-text note). Pending only; a new request clears
    any earlier unanswered code so the dashboard never shows a stale one."""
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    code_type = (code_type or "otp").strip().lower()
    if code_type not in CODE_TYPES:
        raise ValidationError("unknown code type")
    req.code_type = code_type
    req.code_note = (note or "").strip() or None
    req.code_requested_at = utcnow()
    req.code_value = None
    req.code_received_at = None
    req.reviewed_by = reviewer_tid
    await session.commit()
    return req


async def get_pending_code_request(session, user_id: int) -> FreeAccountRequest | None:
    """The user's pending request with an unanswered code request, if any."""
    result = await session.execute(
        select(FreeAccountRequest)
        .where(FreeAccountRequest.user_id == user_id)
        .where(FreeAccountRequest.status == "pending")
        .where(FreeAccountRequest.code_requested_at.is_not(None))
        .where(FreeAccountRequest.code_value.is_(None))
        .order_by(FreeAccountRequest.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def submit_code(session, req_id: int, code: str) -> FreeAccountRequest:
    """Save the code the user sent. Pending only, and only when a code
    was actually requested — a stray message is never stored as a code."""
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    if req.code_requested_at is None:
        raise ValidationError("no code was requested for this account")
    code = (code or "").strip()
    if not code:
        raise ValidationError("code is required")
    req.code_value = code
    req.code_received_at = utcnow()
    await session.commit()
    return req


async def mark_logged_out(session, req_id: int, reviewer_tid: int) -> FreeAccountRequest:
    """Admin confirms he logged out of the account on his phone after
    enabling Play Points. Pending only; unlocks the Approve button."""
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    req.logged_out = True
    req.logged_out_at = utcnow()
    req.reviewed_by = reviewer_tid
    await session.commit()
    return req


async def mark_password_incorrect(session, req_id: int, reviewer_tid: int) -> FreeAccountRequest:
    """The password the user gave does not log in. One wrong password
    costs the user nothing (owner order 1 Dec 2026) — the attempt is
    only counted so the admin can see it; the bot auto-replies asking
    the user to reset (Forgot password) and send the NEW password."""
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    req.password_incorrect = True
    req.password_attempts = (req.password_attempts or 0) + 1
    req.password_incorrect_at = utcnow()
    req.reviewed_by = reviewer_tid
    await session.commit()
    return req


async def update_password(session, req_id: int, new_password: str) -> FreeAccountRequest:
    """Save the NEW password the user sent after resetting it. Pending
    only; clears the incorrect flag so the admin can try logging in
    again. The old password is replaced, never kept."""
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    new_password = (new_password or "").strip()
    if not new_password:
        raise ValidationError("password is required")
    req.password = new_password
    req.password_incorrect = False
    await session.commit()
    return req
