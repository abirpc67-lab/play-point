"""PLAY POINT — Bot subclass that records its own outgoing private
messages for the live session view (owner order 1 Dec 2026).

Every send_message / edit_message_text to a private chat (chat_id > 0)
is saved as a kind='bot' UserMessage row, with the keyboard button
labels appended ("[Buy] [Sell] [Wallet]"), so the dashboard reads like
watching the user use the bot live. Group posts (negative chat ids)
are never logged. Logging happens AFTER the send succeeds and never
breaks sending — any error is swallowed. It only writes to the DB,
never calls the bot again, so it cannot recurse.
"""
from __future__ import annotations

import logging

from aiogram import Bot
from sqlalchemy import select

from app.models import User
from app.services import messages as messages_svc

logger = logging.getLogger("play_point.bot")


def _keyboard_labels(reply_markup) -> list[str]:
    """Button labels from an inline or reply keyboard, in order."""
    if reply_markup is None:
        return []
    rows = getattr(reply_markup, "inline_keyboard", None)
    if rows is None:
        rows = getattr(reply_markup, "keyboard", None) or []
    labels = []
    for row in rows:
        for button in row:
            text = getattr(button, "text", None)
            if text:
                labels.append(text)
    return labels


class LoggingBot(Bot):
    """An aiogram Bot that logs its own private replies for the
    live session view. Pass the app's session_factory; with None the
    bot behaves exactly like a plain Bot (no logging)."""

    def __init__(self, *args, session_factory=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._session_factory = session_factory

    async def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        result = await super().send_message(
            chat_id=chat_id, text=text, reply_markup=reply_markup, **kwargs
        )
        await self._log_outgoing(chat_id, text, reply_markup)
        return result

    async def edit_message_text(
        self, text, chat_id=None, message_id=None,
        inline_message_id=None, reply_markup=None, **kwargs,
    ):
        result = await super().edit_message_text(
            text=text, chat_id=chat_id, message_id=message_id,
            inline_message_id=inline_message_id,
            reply_markup=reply_markup, **kwargs,
        )
        if chat_id is not None:
            await self._log_outgoing(chat_id, text, reply_markup)
        return result

    async def _log_outgoing(self, chat_id, text, reply_markup) -> None:
        try:
            if self._session_factory is None:
                return
            # Private chats only: group ids are negative, @usernames are
            # strings — neither is ever logged.
            if not isinstance(chat_id, int) or chat_id <= 0:
                return
            if not text:
                return
            display = text
            labels = _keyboard_labels(reply_markup)
            if labels:
                display = f"{text}\n{' '.join(f'[{label}]' for label in labels)}"
            async with self._session_factory() as session:
                user = (
                    await session.execute(
                        select(User).where(User.telegram_id == chat_id)
                    )
                ).scalars().first()
                if user is None:
                    return
                await messages_svc.log_outgoing(session, user, display)
        except Exception:  # noqa: BLE001 — logging never breaks sending
            logger.exception("failed to log bot reply for live session view")
