"""PLAY POINT — bot factory (aiogram 3)."""
from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.handlers import register_all
from app.bot.middlewares import UserMiddleware
from app.config import Settings

logger = logging.getLogger("play_point.bot")


def create_dispatcher(session_factory, settings: Settings) -> Dispatcher:
    dp = Dispatcher()
    dp["session_factory"] = session_factory
    dp["settings"] = settings
    middleware = UserMiddleware(session_factory)
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)
    register_all(dp)

    @dp.errors()
    async def errors_handler(event, error):
        # Never log update content that might contain secrets.
        logger.exception("bot error: %s: %s", type(error).__name__, error)
        return True

    return dp


def create_bot(settings: Settings) -> Bot:
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
