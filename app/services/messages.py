"""PLAY POINT — live inbox: user DMs saved for the website dashboard.

Owner order 1 Dec 2026: when a user messages the bot, the message must
be visible LIVE on the website, full history. The bot middleware logs
every private DM here; the dashboard reads the same table, so new
messages appear within seconds (the pages poll their JSON endpoints).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserMessage


async def log_incoming(
    session: AsyncSession, user: User, text: str, kind: str = "user",
) -> UserMessage:
    """Save one incoming user message (direction='in', unread).
    ``kind`` is 'user' (typed) or 'tap' (button tap)."""
    row = UserMessage(
        user_id=user.id, telegram_id=user.telegram_id,
        direction="in", kind=kind, text=text, is_read=False,
    )
    session.add(row)
    await session.commit()
    return row


async def log_tap(session: AsyncSession, user: User, label: str) -> UserMessage:
    """Save one button tap (kind='tap', direction='in', unread)."""
    return await log_incoming(session, user, f"👆 Tapped: {label}", kind="tap")


async def log_outgoing(session: AsyncSession, user: User, text: str) -> UserMessage:
    """Save one bot reply (kind='bot', direction='out', already read —
    it is the bot's own message, not something awaiting the admin)."""
    row = UserMessage(
        user_id=user.id, telegram_id=user.telegram_id,
        direction="out", kind="bot", text=text, is_read=True,
    )
    session.add(row)
    await session.commit()
    return row


async def list_conversations(session: AsyncSession, limit: int = 50) -> list[dict]:
    """One row per user who messaged: latest message + unread count,
    newest conversation first."""
    sub = (
        select(UserMessage.user_id, func.max(UserMessage.id).label("last_id"))
        .group_by(UserMessage.user_id)
        .subquery()
    )
    stmt = (
        select(UserMessage, User)
        .join(sub, UserMessage.id == sub.c.last_id)
        .join(User, User.id == UserMessage.user_id)
        .order_by(UserMessage.id.desc())
        .limit(limit)
    )
    latest = (await session.execute(stmt)).all()
    unread_rows = (
        await session.execute(
            select(UserMessage.user_id, func.count())
            .where(UserMessage.direction == "in", UserMessage.is_read.is_(False))
            .group_by(UserMessage.user_id)
        )
    ).all()
    unread = {user_id: count for user_id, count in unread_rows}
    out = []
    for msg, user in latest:
        out.append({
            "user_id": user.id,
            "telegram_id": user.telegram_id,
            "username": user.username,
            "first_name": user.first_name,
            "last_text": msg.text,
            "last_created_at": msg.created_at,
            "unread": unread.get(user.id, 0),
        })
    return out


async def list_user_messages(
    session: AsyncSession, user_id: int, limit: int = 200,
) -> list[UserMessage]:
    """Full history with one user, oldest first."""
    stmt = (
        select(UserMessage)
        .where(UserMessage.user_id == user_id)
        .order_by(UserMessage.id.asc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def list_new_messages(
    session: AsyncSession, user_id: int, after_id: int,
) -> list[UserMessage]:
    """Messages after ``after_id`` — the live-poll endpoint."""
    stmt = (
        select(UserMessage)
        .where(UserMessage.user_id == user_id, UserMessage.id > after_id)
        .order_by(UserMessage.id.asc())
        .limit(100)
    )
    return list((await session.execute(stmt)).scalars().all())


async def mark_read(session: AsyncSession, user_id: int) -> None:
    """Mark a user's incoming messages read (admin opened the chat)."""
    stmt = (
        select(UserMessage)
        .where(
            UserMessage.user_id == user_id,
            UserMessage.direction == "in",
            UserMessage.is_read.is_(False),
        )
    )
    for msg in (await session.execute(stmt)).scalars().all():
        msg.is_read = True
    await session.commit()
