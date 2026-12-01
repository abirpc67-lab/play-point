"""PLAY POINT — main entry point.

Starts the Telegram bot (polling) and the web admin dashboard together.

- No BOT_TOKEN in the environment -> prints a bilingual message and exits
  with code 2 (the bot cannot run without a token; the token is never
  logged, only shown masked).
- Set PLAY_POINT_WEB_ONLY=1 to run just the dashboard (useful for testing
  the admin panel without a token).
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.bot import create_bot, create_dispatcher
from app.config import get_settings
from app.database import close_db, get_engine, get_session_factory, init_db
from app.security import mask_secret
from app.services import admin as admin_svc
from app.services import scheduler as scheduler_svc
from app.web.admin_app import create_admin_app

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(LOG_DIR / "play_point.log", encoding="utf-8"),
        ],
    )


async def main() -> int:
    settings = get_settings()
    setup_logging(settings.log_level)
    logger = logging.getLogger("play_point")
    logger.info("PLAY POINT starting | %s", settings)

    # PID file so STOP_PLAY_POINT.bat can stop exactly this process.
    (LOG_DIR / "play_point.pid").write_text(str(os.getpid()), encoding="utf-8")

    await init_db()
    session_factory = get_session_factory()
    async with session_factory() as session:
        await admin_svc.ensure_roles_exist(session)
        for tid in sorted(settings.admin_ids):
            await admin_svc.bootstrap_super_admin(session, tid)
    logger.info("Database ready. Bootstrap super admins: %s", sorted(settings.admin_ids))

    admin_app = None
    web_only = os.getenv("PLAY_POINT_WEB_ONLY", "") == "1"

    if web_only:
        admin_app = create_admin_app(session_factory, settings)
        logger.info("Web-only mode: dashboard at http://%s:%s", settings.web_host, settings.web_port)
        await _serve_web(admin_app, settings)
        return 0

    if not settings.bot_token or settings.bot_token.startswith("PASTE_"):
        print(
            "\n❌ BOT_TOKEN is missing.\n"
            "   Copy .env.example to .env and paste your bot token from @BotFather.\n"
            "   .env ফাইলে আপনার বটের টোকেন বসান (BotFather থেকে নিয়ে)।\n"
            "   The token is never shown in logs or chat.\n"
        )
        return 2

    logger.info("Bot token present: %s", mask_secret(settings.bot_token))
    bot = create_bot(settings, session_factory)
    dp = create_dispatcher(session_factory, settings)
    # The dashboard gets the bot so web approve/reject decisions notify
    # users on Telegram, exactly like the /admin panel does.
    admin_app = create_admin_app(session_factory, settings, bot=bot)

    import uvicorn  # noqa: PLC0415

    config = uvicorn.Config(
        admin_app, host=settings.web_host, port=settings.web_port, log_level="warning"
    )
    server = uvicorn.Server(config)
    logger.info("Dashboard at http://%s:%s", settings.web_host, settings.web_port)
    logger.info("Bot polling started.")

    stop = asyncio.Event()

    def _shutdown(*_args):
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, _shutdown)
        except NotImplementedError:
            pass

    try:
        await asyncio.gather(
            dp.start_polling(bot),
            server.serve(),
            scheduler_svc.run_scheduler(bot, session_factory, settings),
        )
    finally:
        await close_db()
        logger.info("PLAY POINT stopped.")
    return 0


async def _serve_web(admin_app, settings) -> None:
    import uvicorn  # noqa: PLC0415

    config = uvicorn.Config(
        admin_app, host=settings.web_host, port=settings.web_port, log_level="info"
    )
    await uvicorn.Server(config).serve()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
