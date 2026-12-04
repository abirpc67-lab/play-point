"""PLAY POINT — bot middlewares.

- Registers the Telegram user on first sight (with referral support).
- Blocks suspended users and, when maintenance mode is on, everyone
  except admins.
- Per-user rate limiting.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.config import get_settings
from app.i18n import t
from app.security import RateLimitExceeded, bot_limiter
from app.services import admin as admin_svc
from app.services import messages as messages_svc
from app.services import users as users_svc

logger = logging.getLogger("play_point.bot")


class UserMiddleware(BaseMiddleware):
    def __init__(self, session_factory):
        super().__init__()
        self.session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if user is None:
            return await handler(event, data)

        # Rate limit first — cheap, no DB.
        try:
            await bot_limiter.check(f"user:{user.id}")
        except RateLimitExceeded:
            await self._reply_blocked(event, t("rate_limited", "en"))
            return None

        settings = get_settings()
        async with self.session_factory() as session:
            db_user, _created = await users_svc.get_or_create_user(
                session,
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                default_language=settings.default_language,
            )
            data["db_user"] = db_user
            data["user_created"] = _created
            data["lang"] = db_user.language
            is_admin = await admin_svc.is_admin(session, user.id)
            data["is_admin"] = is_admin

            if db_user.is_suspended():
                await self._reply_blocked(
                    event, t("suspended", db_user.language)
                )
                return None
            if await admin_svc.maintenance_enabled(session) and not is_admin:
                await self._reply_blocked(
                    event, t("maintenance", db_user.language)
                )
                return None

            # Leave-guard (owner order 1 Dec 2026, MUST): a user who
            # leaves ANY force-join group loses bot access until they
            # re-join (Verify again). Checked on every private update
            # for verified users; a failed check fails open (the next
            # update checks again) so a Telegram hiccup never locks
            # everyone out.
            # Audit fix (4 Dec 2026, CRITICAL): the old condition read
            # event.chat, but CallbackQuery has NO chat attribute — the
            # guard never ran on button taps, so a user who left a
            # group kept full bot access via every dashboard button.
            # Derive the chat from the callback's message instead.
            event_chat = getattr(event, "chat", None)
            if event_chat is None and isinstance(event, CallbackQuery):
                msg = getattr(event, "message", None)
                event_chat = getattr(msg, "chat", None) if msg is not None else None
            if (
                not is_admin
                and db_user.join_verified
                and event_chat is not None
                and getattr(event_chat, "type", None) == "private"
            ):
                bot = data.get("bot")
                if bot is not None:
                    from app.bot.handlers.join import GROUP_LINKS, missing_groups
                    from app.bot.keyboards import join_keyboard
                    missing = await missing_groups(bot, user.id)
                    if missing:
                        db_user.join_verified = False
                        await session.commit()
                        logger.warning(
                            "leave-guard: user %s left %s; bot access revoked",
                            user.id, "+".join(missing),
                        )
                        text = t(
                            "join_left", db_user.language,
                            groups=" + ".join(missing),
                        )
                        try:
                            if isinstance(event, CallbackQuery):
                                from app.bot.handlers.common import answer_or_edit
                                await answer_or_edit(
                                    event, text, join_keyboard(db_user.language, GROUP_LINKS)
                                )
                            elif isinstance(event, Message):
                                await event.answer(
                                    text,
                                    reply_markup=join_keyboard(db_user.language, GROUP_LINKS),
                                )
                        except Exception:
                            logger.exception("failed to send leave-guard reply")
                        return None

        return await handler(event, data)

    async def _reply_blocked(self, event: TelegramObject, text: str) -> None:
        try:
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(text)
        except Exception:  # noqa: BLE001 — never crash the middleware
            logger.exception("failed to send blocked-user reply")


# Media messages have no text — the inbox shows a short label instead.
_MEDIA_LABELS = {
    "photo": "📷 Photo",
    "video": "🎬 Video",
    "voice": "🎤 Voice message",
    "video_note": "🎬 Video message",
    "audio": "🎵 Audio",
    "document": "📎 File",
    "sticker": "🎭 Sticker",
    "animation": "🎬 GIF",
    "location": "📍 Location",
    "contact": "👤 Contact",
}


class MessageLogMiddleware(BaseMiddleware):
    """Save every private DM for the live website inbox.

    Runs as an outer message middleware (registered after
    UserMiddleware, so ``data['db_user']`` is already set). Only
    private chats, only real users (never bots, never groups). The log
    happens BEFORE the handler runs, so the inbox shows the message
    even if handling fails — and logging never breaks handling: any
    error here is swallowed.

    Since 1 Dec 2026 (live session view) it also runs on callback
    queries: every button tap in a private chat is logged as a
    kind='tap' row ("👆 Tapped: {button text}"), so the dashboard
    reads like watching the user use the bot live.
    """

    def __init__(self, session_factory):
        super().__init__()
        self.session_factory = session_factory

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message):
            await self._log(event, data)
        elif isinstance(event, CallbackQuery):
            await self._log_tap(event, data)
        return await handler(event, data)

    async def _log_tap(self, event: CallbackQuery, data: dict[str, Any]) -> None:
        try:
            if event.data is None:
                return
            message = event.message
            if message is None or message.chat.type != "private":
                return
            user = event.from_user
            if user is None or user.is_bot:
                return
            label = self._button_label(message, event.data) or event.data[:40]
            async with self.session_factory() as session:
                db_user = data.get("db_user")
                if db_user is None:
                    db_user, _ = await users_svc.get_or_create_user(
                        session, telegram_id=user.id, username=user.username,
                        first_name=user.first_name,
                        default_language=get_settings().default_language,
                    )
                await messages_svc.log_tap(session, db_user, label)
        except Exception:  # noqa: BLE001 — inbox logging never breaks the bot
            logger.exception("failed to log button tap for inbox")

    @staticmethod
    def _button_label(message: Message, callback_data: str) -> str | None:
        """The text of the inline button whose callback_data was tapped,
        or None when the keyboard is gone / has no such button."""
        markup = getattr(message, "reply_markup", None)
        if markup is None:
            return None
        for row in getattr(markup, "inline_keyboard", []) or []:
            for button in row:
                if getattr(button, "callback_data", None) == callback_data:
                    return button.text
        return None

    async def _log(self, event: Message, data: dict[str, Any]) -> None:
        try:
            if event.chat.type != "private":
                return
            user = event.from_user
            if user is None or user.is_bot:
                return
            text = event.text or event.caption
            if not text:
                text = _MEDIA_LABELS.get(event.content_type, "📎 Message")
            if not text:
                return
            async with self.session_factory() as session:
                db_user = data.get("db_user")
                if db_user is None:
                    db_user, _ = await users_svc.get_or_create_user(
                        session, telegram_id=user.id, username=user.username,
                        first_name=user.first_name,
                        default_language=get_settings().default_language,
                    )
                await messages_svc.log_incoming(session, db_user, text)
        except Exception:  # noqa: BLE001 — inbox logging never breaks the bot
            logger.exception("failed to log user message for inbox")
