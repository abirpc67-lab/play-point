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

        return await handler(event, data)

    async def _reply_blocked(self, event: TelegramObject, text: str) -> None:
        try:
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(text)
        except Exception:  # noqa: BLE001 — never crash the middleware
            logger.exception("failed to send blocked-user reply")
