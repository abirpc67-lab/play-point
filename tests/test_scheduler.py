"""In-app scheduler (smart batch 3): daily report, deal post, weekly
totals and the pile-up alert — each once per period, never doubled
after a restart."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.models import Order
from app.services import admin as admin_svc
from app.services import scheduler as scheduler_svc
from tests.conftest import make_user
from tests.test_payment_proofs import _FakeBot

DHAKA = ZoneInfo("Asia/Dhaka")


def _settings():
    return SimpleNamespace(admin_ids=[8502501681])


def _at(day: datetime, hour: int, minute: int = 0) -> datetime:
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=DHAKA)


async def _mark_done(factory, **markers):
    async with factory() as s:
        for key, value in markers.items():
            await admin_svc.set_setting(s, key, value)
        await s.commit()


async def _seed_pending_orders(factory, n: int):
    async with factory() as s:
        user = await make_user(s, telegram_id=771, username="buyerone")
        for i in range(n):
            s.add(Order(
                order_number=f"PP-20261201-0001{i:02d}", user_id=user.id,
                kind="sell", category="play_credit", quantity=Decimal("1"),
                unit_price=Decimal("60.00"), total_amount=Decimal("60.00"),
                payout_amount=Decimal("60.00"), status="pending",
            ))
        await s.commit()


async def test_daily_report_runs_once_per_day(session_factory):
    """#15: the 07:00 report goes to the admins once; a second tick
    the same day sends nothing."""
    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 7, 30))
    assert ran == ["daily_report"]
    assert any(chat == 8502501681 and "Daily Report" in text for chat, text in fake.sent)
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 8, 0))
    assert ran == []
    assert len(fake.sent) == 1


async def test_deal_post_goes_to_main_group_at_21(session_factory):
    """#33: the 21:00 deal post lands in the Main group only."""
    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-01")
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 21, 5))
    assert ran == ["deal_post"]
    assert any(chat == -5362892194 and "Today's deals" in text for chat, text in fake.sent)


async def test_weekly_totals_on_sunday_21(session_factory):
    """#36: Sunday 21:00 posts the 7-day totals to Payment Proof."""
    fake = _FakeBot()
    # 2026-12-06 is a Sunday.
    sunday = datetime(2026, 12, 6, tzinfo=DHAKA)
    assert sunday.weekday() == 6
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-06",
                     scheduler_last_deal_post="2026-12-06")
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(sunday, 21, 5))
    assert ran == ["weekly_totals"]
    assert any(chat == -5167898134 and "Weekly Totals" in text for chat, text in fake.sent)


async def test_pileup_alert_and_cooldown(session_factory):
    """#17: 6+ pending items alert the admins; a second tick within
    6 hours stays quiet."""
    fake = _FakeBot()
    await _seed_pending_orders(session_factory, 6)
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-01",
                     scheduler_last_deal_post="2026-12-01",
                     scheduler_last_weekly="2026-W49")
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 12, 0))
    assert ran == ["pileup_alert"]
    assert any("piling up" in text for _, text in fake.sent)
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 13, 0))
    assert ran == []


async def test_no_pileup_alert_when_queue_is_small(session_factory):
    """#17: a small queue sends no alert."""
    fake = _FakeBot()
    await _seed_pending_orders(session_factory, 2)
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-01",
                     scheduler_last_deal_post="2026-12-01",
                     scheduler_last_weekly="2026-W49")
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 12, 0))
    assert ran == []
