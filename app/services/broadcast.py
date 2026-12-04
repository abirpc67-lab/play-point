"""PLAY POINT — broadcast a notification to every active user.

Dashboard option (owner order 1 Dec 2026): the admin writes one message
(English + Bangla) and every active user gets it as a bot DM in their own
language. Suspended users are skipped; one user's failure (blocked the
bot, never pressed /start) never stops the rest.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram.exceptions import TelegramRetryAfter
from sqlalchemy import select

from app.models import BroadcastLog, User

logger = logging.getLogger(__name__)

# Small gap between DMs so a big user list stays inside Telegram's limits.
SEND_DELAY_SECONDS = 0.05


async def active_recipients(session) -> list[User]:
    rows = (await session.execute(
        select(User).where(User.status == "active").order_by(User.id)
    )).scalars().all()
    return list(rows)


async def send_broadcast(bot, session_factory, text_en: str, text_bn: str) -> tuple[int, int]:
    """DM every active user in their own language. Returns (sent, failed)."""
    async with session_factory() as session:
        users = await active_recipients(session)
        targets = [(u.telegram_id, u.language or "en") for u in users]
    sent = failed = 0
    for telegram_id, lang in targets:
        text = text_bn if lang == "bn" else text_en
        try:
            await bot.send_message(telegram_id, text)
            sent += 1
        except TelegramRetryAfter as exc:
            # Audit fix (4 Dec 2026): a 429 used to count as a plain
            # failure and the broadcast ploughed on at 20 msgs/sec,
            # under-delivering. Honour retry_after, then retry once.
            wait = max(0, exc.retry_after)
            logger.warning(
                "broadcast: flood control, waiting %ss before retry for %s",
                wait, telegram_id,
            )
            await asyncio.sleep(wait)
            try:
                await bot.send_message(telegram_id, text)
                sent += 1
            except Exception:
                failed += 1
                logger.warning("broadcast failed for %s", telegram_id, exc_info=True)
        except Exception:
            failed += 1
            logger.warning("broadcast failed for %s", telegram_id, exc_info=True)
        await asyncio.sleep(SEND_DELAY_SECONDS)
    return sent, failed


async def run_broadcast(bot, session_factory, log_id: int, text_en: str, text_bn: str) -> None:
    """Background runner: sends, then records the counts on the log row."""
    sent, failed = await send_broadcast(bot, session_factory, text_en, text_bn)
    async with session_factory() as session:
        log = await session.get(BroadcastLog, log_id)
        if log is not None:
            log.sent_count = sent
            log.failed_count = failed
            log.status = "done"
            await session.commit()
