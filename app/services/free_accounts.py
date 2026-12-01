"""PLAY POINT — free Play Points account requests.

Owner order 1 Dec 2026: a user picks a country, gives a Google email +
password, and the owner enables Play Points for that account himself
(on his own phone) and approves the request from the dashboard. The bot
never logs in anywhere — it only collects the request and queues it.

One free account per user ("must be"): a new request is refused while
a pending or approved one exists for that user. A rejected request may
be retried — no free account was delivered.
"""
from __future__ import annotations

import re

from sqlalchemy import select

from app.models import FreeAccountRequest
from app.security import AlreadyProcessedError, ValidationError
from app.utils import utcnow

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def has_active_request(session, user_id: int) -> bool:
    """True when the user already has a pending or approved request."""
    result = await session.execute(
        select(FreeAccountRequest.id)
        .where(FreeAccountRequest.user_id == user_id)
        .where(FreeAccountRequest.status.in_(("pending", "approved")))
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def create_request(session, user, product_id: int, email: str, password: str) -> FreeAccountRequest:
    """Create a pending request. Raises ValidationError on a bad email /
    empty password, or when the user already has an active request."""
    email = (email or "").strip()
    password = (password or "").strip()
    if not _EMAIL_RE.match(email):
        raise ValidationError("enter a valid email address")
    if not password:
        raise ValidationError("password is required")
    if await has_active_request(session, user.id):
        raise ValidationError("you already have a free account request")
    req = FreeAccountRequest(
        user_id=user.id, product_id=product_id, email=email, password=password,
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
    req.status = "approved"
    req.reviewed_by = reviewer_tid
    req.reviewed_at = utcnow()
    await session.commit()
    return req


async def reject_request(session, req_id: int, reviewer_tid: int) -> FreeAccountRequest:
    req = await get_request(session, req_id)
    if req is None:
        raise ValidationError("request not found")
    if req.status != "pending":
        raise AlreadyProcessedError(f"request already {req.status}")
    req.status = "rejected"
    req.reviewed_by = reviewer_tid
    req.reviewed_at = utcnow()
    await session.commit()
    return req
