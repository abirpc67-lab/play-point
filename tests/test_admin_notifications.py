"""Order notifications to ALL admins (owner order 1 Dec 2026): a new
order must DM him AND the other admin (Faihan). Previously notify_admins
only used the env ADMIN_IDS (owner only), so Faihan got nothing.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.bot.handlers.common import notify_admins
from app.models import Admin
from app.services import admin as admin_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot
from tests.test_scheduler import _at, _settings

DHAKA = ZoneInfo("Asia/Dhaka")


async def _seed_db_admin(session, telegram_id: int = 6247366864):
    user = await make_user(session, telegram_id=telegram_id, username="faihan1020")
    session.add(Admin(user_id=user.id, added_by=8502501681))
    await session.commit()
    return user


async def test_admin_telegram_ids_includes_db_admins(session_factory):
    """admin_telegram_ids = env ADMIN_IDS + every admin in the DB."""
    async with session_factory() as s:
        await _seed_db_admin(s)
        ids = await admin_svc.admin_telegram_ids(s)
        assert 6247366864 in ids


async def test_notify_admins_dms_db_admin(session_factory):
    """notify_admins with a session reaches the DB admin, not just the
    env list."""
    fake = _FakeBot()
    async with session_factory() as s:
        await _seed_db_admin(s)
    await notify_admins(fake, "🛒 New sell order!", session_factory=session_factory)
    assert any(chat == 6247366864 and "New sell order" in text
               for chat, text in fake.sent)


async def test_notify_admins_without_session_still_works():
    """Without a session_factory the env-only fallback still sends —
    the notification must never break the order."""
    from app.config import get_settings  # noqa: PLC0415
    fake = _FakeBot()
    await notify_admins(fake, "test")
    for chat, _ in fake.sent:
        assert chat in get_settings().admin_ids


async def test_daily_report_goes_to_db_admin(session_factory):
    """The 07:00 daily report DM also reaches the DB admin."""
    from app.services import scheduler as scheduler_svc  # noqa: PLC0415

    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    async with session_factory() as s:
        await _seed_db_admin(s)
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 7, 30))
    assert "daily_report" in ran
    assert any(chat == 6247366864 and "Daily Report" in text for chat, text in fake.sent)
