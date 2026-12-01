"""PLAY POINT — in-app scheduler (smart batch 3, owner order 1 Dec 2026).

One background task, waking every 5 minutes, that sends:

- #15 daily report DM to the admins at 07:00 Dhaka — yesterday's orders
  and revenue, plus everything still pending right now.
- #33 daily deal post to the Main group at 21:00 Dhaka — today's
  approved deals (count + revenue).
- #36 weekly totals post to the Payment Proof group, Sundays 21:00
  Dhaka — the last 7 days' orders, revenue, deposits and withdrawals.
- #17 pile-up alert DM to the admins when work piles up (6+ pending
  items, or anything waiting over 24 hours) — at most once per 6 hours.

Last-run markers live in SystemSetting, so a bot restart never
double-sends for the same day. Every send is best-effort: a Telegram
failure is logged and never crashes the bot.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models import (
    DepositRequest,
    FreeAccountRequest,
    Order,
    UserMessage,
    WithdrawalRequest,
)
from app.services import admin as admin_svc
from app.services import group_posts as group_posts_svc
from app.services import reports as reports_svc
from app.utils import money_str, utcnow

logger = logging.getLogger(__name__)

DHAKA = ZoneInfo("Asia/Dhaka")
PILEUP_MIN_ITEMS = 6
PILEUP_ALERT_COOLDOWN = timedelta(hours=6)


def _dhaka_now() -> datetime:
    return datetime.now(DHAKA)


async def _pending_summary(session) -> dict:
    """Counts + oldest waiting time across everything that can wait."""
    pending = 0
    oldest = None
    for model in (Order, DepositRequest, WithdrawalRequest, FreeAccountRequest):
        if model is Order:
            cond = model.status.in_(["pending", "under_review"])
        else:
            cond = model.status == "pending"
        rows = (await session.execute(
            select(model.created_at).where(cond)
        )).scalars().all()
        pending += len(rows)
        for created in rows:
            if created is not None and (oldest is None or created < oldest):
                oldest = created
    unread = (await session.execute(
        select(func.count(UserMessage.id)).where(UserMessage.is_read.is_(False))
    )).scalar_one()
    return {"pending": pending, "oldest": oldest, "unread": unread}


def _waiting_str(value) -> str:
    if value is None:
        return "—"
    dt = value if getattr(value, "tzinfo", None) else value.replace(tzinfo=timezone.utc)
    secs = max(0, int((utcnow() - dt).total_seconds()))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h {secs % 3600 // 60}m"
    return f"{secs // 86400}d {secs % 86400 // 3600}h"


async def daily_report_text(session) -> str:
    """#15: yesterday's numbers + what's still waiting."""
    yesterday = utcnow() - timedelta(days=1)
    report = await reports_svc.daily_report(session, yesterday)
    pending = await _pending_summary(session)
    lines = [
        "📊 PLAY POINT — Daily Report",
        f"📅 Yesterday ({yesterday.strftime('%d %b %Y')}):",
        f"• Orders: {report['orders']} (completed {report['completed_orders']})",
        f"• Revenue: {money_str(report['completed_volume_bdt'])} BDT",
        f"• New users: {report['new_users']}",
        "",
        "⏳ Still pending:",
        f"• Orders / deposits / withdrawals / free accounts: {pending['pending']}",
        f"• Unread messages: {pending['unread']}",
    ]
    if pending["oldest"] is not None:
        lines.append(f"• Oldest waiting: {_waiting_str(pending['oldest'])}")
    return "\n".join(lines)


async def deal_post_text(session) -> str:
    """#33: today's approved deals, for the Main group."""
    report = await reports_svc.daily_report(session, utcnow())
    return (
        "🎉 Today's deals — PLAY POINT\n"
        f"📋 Orders today: {report['orders']} "
        f"(completed {report['completed_orders']})\n"
        f"💰 Revenue today: {money_str(report['completed_volume_bdt'])} BDT\n"
        "🛒 Buy & sell Play Points safely — @playpointbd_official_bot"
    )


async def weekly_totals_text(session) -> str:
    """#36: the last 7 days, for the Payment Proof group."""
    since = utcnow() - timedelta(days=7)
    orders = (await session.execute(
        select(func.count(Order.id)).where(
            Order.created_at >= since,
            Order.status.in_(["approved", "completed"]),
        )
    )).scalar_one()
    revenue = (await session.execute(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.created_at >= since,
            Order.status.in_(["approved", "completed"]),
        )
    )).scalar_one()
    deps = (await session.execute(
        select(func.count(DepositRequest.id)).where(
            DepositRequest.created_at >= since,
            DepositRequest.status == "approved",
        )
    )).scalar_one()
    wds = (await session.execute(
        select(func.count(WithdrawalRequest.id)).where(
            WithdrawalRequest.created_at >= since,
            WithdrawalRequest.status == "approved",
        )
    )).scalar_one()
    return (
        "📊 PLAY POINT — Weekly Totals (last 7 days)\n"
        f"📋 Orders approved: {orders}\n"
        f"💰 Revenue: {money_str(revenue)} BDT\n"
        f"⬇️ Deposits approved: {deps}\n"
        f"⬆️ Withdrawals approved: {wds}"
    )


async def pileup_alert_text(session) -> str | None:
    """#17: returns the alert text when work has piled up, else None."""
    pending = await _pending_summary(session)
    oldest = pending["oldest"]
    over_24h = False
    if oldest is not None:
        dt = oldest if getattr(oldest, "tzinfo", None) else oldest.replace(tzinfo=timezone.utc)
        over_24h = (utcnow() - dt) >= timedelta(hours=24)
    if pending["pending"] < PILEUP_MIN_ITEMS and not over_24h:
        return None
    return (
        "⚠️ PLAY POINT — work is piling up!\n"
        f"⏳ Pending items: {pending['pending']}\n"
        f"💬 Unread messages: {pending['unread']}\n"
        f"🕐 Oldest waiting: {_waiting_str(oldest)}\n"
        "👉 Open the dashboard and clear the queue: "
        "https://play-point-3863.onrender.com"
    )


async def _send_admins(bot, settings, text: str) -> None:
    for tid in sorted(settings.admin_ids):
        try:
            await bot.send_message(tid, text)
        except Exception as exc:  # noqa: BLE001 - best effort, never crash
            logger.warning("scheduler: failed to DM admin %s: %s", tid, exc)


async def _send_group(bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id, text)
    except Exception as exc:  # noqa: BLE001 - best effort, never crash
        logger.warning("scheduler: failed to post to group %s: %s", chat_id, exc)


async def tick_once(bot, session_factory, settings, now: datetime | None = None) -> list[str]:
    """Run every due job once. Returns the names of the jobs that ran
    (used by tests; production calls this from run_scheduler)."""
    now = now or _dhaka_now()
    today = now.strftime("%Y-%m-%d")
    week = now.strftime("%Y-W%V")
    ran: list[str] = []
    async with session_factory() as session:
        # #15 daily report — 07:00 or later, once per day.
        last_report = await admin_svc.get_setting(session, "scheduler_last_daily_report", "")
        if last_report != today and now.hour >= 7:
            await _send_admins(bot, settings, await daily_report_text(session))
            await admin_svc.set_setting(session, "scheduler_last_daily_report", today)
            ran.append("daily_report")
        # #33 daily deal post — 21:00 or later, once per day.
        last_deal = await admin_svc.get_setting(session, "scheduler_last_deal_post", "")
        if last_deal != today and now.hour >= 21:
            await _send_group(bot, group_posts_svc.main_group_chat_id(),
                              await deal_post_text(session))
            await admin_svc.set_setting(session, "scheduler_last_deal_post", today)
            ran.append("deal_post")
        # #36 weekly totals — Sunday 21:00 or later (Monday catch-up),
        # once per ISO week.
        last_weekly = await admin_svc.get_setting(session, "scheduler_last_weekly", "")
        if last_weekly != week and ((now.weekday() == 6 and now.hour >= 21)
                                    or now.weekday() == 0):
            await _send_group(bot, group_posts_svc.payment_proof_group_id(),
                              await weekly_totals_text(session))
            await admin_svc.set_setting(session, "scheduler_last_weekly", week)
            ran.append("weekly_totals")
        # #17 pile-up alert — at most once per 6 hours.
        last_alert = await admin_svc.get_setting(session, "scheduler_last_pileup_alert", "")
        alert_due = True
        if last_alert:
            try:
                alert_due = (utcnow() - datetime.fromisoformat(last_alert)) >= PILEUP_ALERT_COOLDOWN
            except ValueError:
                alert_due = True
        if alert_due:
            text = await pileup_alert_text(session)
            if text is not None:
                await _send_admins(bot, settings, text)
                await admin_svc.set_setting(
                    session, "scheduler_last_pileup_alert", utcnow().isoformat())
                ran.append("pileup_alert")
    return ran


async def run_scheduler(bot, session_factory, settings) -> None:
    """Background task started from main(): tick every 5 minutes."""
    logger.info("Scheduler started (daily report 07:00, deal post 21:00, weekly Sun 21:00 Dhaka).")
    while True:
        try:
            ran = await tick_once(bot, session_factory, settings)
            if ran:
                logger.info("Scheduler ran: %s", ", ".join(ran))
        except Exception as exc:  # noqa: BLE001 - the loop must never die
            logger.warning("Scheduler tick failed: %s", exc)
        await asyncio.sleep(300)
