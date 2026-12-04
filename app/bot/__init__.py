"""PLAY POINT — bot factory (aiogram 3)."""
from __future__ import annotations

import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode

from aiogram.types import ErrorEvent

from app.bot.handlers import register_all
from app.bot.logging_bot import LoggingBot
from app.bot.middlewares import MessageLogMiddleware, UserMiddleware
from app.config import Settings

logger = logging.getLogger("play_point.bot")


def create_dispatcher(session_factory, settings: Settings) -> Dispatcher:
    dp = Dispatcher()
    dp["session_factory"] = session_factory
    dp["settings"] = settings
    middleware = UserMiddleware(session_factory)
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)
    # Live inbox: log every private DM (registered after UserMiddleware,
    # so data['db_user'] is already set when it runs).
    dp.message.outer_middleware(MessageLogMiddleware(session_factory))
    # Live session view: log button taps the same way (kind='tap').
    dp.callback_query.outer_middleware(MessageLogMiddleware(session_factory))
    register_all(dp)

    @dp.errors()
    async def errors_handler(event: ErrorEvent):
        # aiogram 3.34 passes a single ErrorEvent; the exception is on it.
        # Never log update content that might contain secrets.
        exc = event.exception
        logger.exception("bot error: %s: %s", type(exc).__name__, exc)
        # Audit fix (4 Dec 2026): the handler only logged — the user
        # got NOTHING (a spinner that never ends) when a confirm or
        # any other handler crashed. Tell them something went wrong
        # instead. Best effort only: answering can itself fail (e.g.
        # the user blocked the bot), and that must never raise here.
        try:
            from aiogram.types import CallbackQuery as _CbQuery  # noqa: PLC0415
            from aiogram.types import Message as _Msg  # noqa: PLC0415

            from app.i18n import t as _t  # noqa: PLC0415

            update = event.update
            text = _t("error_generic", settings.default_language)
            cb = update if isinstance(update, _CbQuery) else getattr(update, "callback_query", None)
            msg = update if isinstance(update, _Msg) else getattr(update, "message", None)
            if cb is not None:
                await cb.answer(text, show_alert=True)
            elif msg is not None:
                await msg.answer(text)
        except Exception:  # noqa: BLE001 — error reporting never raises
            pass
        return True

    return dp


def create_bot(settings: Settings, session_factory=None) -> Bot:
    # The Muse VM reaches the internet only through an egress proxy, and
    # aiohttp does not read proxy env vars on its own — without this the
    # bot cannot reach api.telegram.org from the VM. On the owner's PC
    # there is no such variable, so the bot connects directly there.
    # The proxy URL is never logged.
    proxy = os.getenv("HTTPS_PROXY") or os.getenv("HTTP_PROXY")
    session = AiohttpSession(proxy=proxy) if proxy else None
    # LoggingBot records the bot's own private replies for the live
    # session view (dashboard /messages); with no session_factory it
    # behaves exactly like a plain Bot.
    return LoggingBot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=session,
        session_factory=session_factory,
    )
