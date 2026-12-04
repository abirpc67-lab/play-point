"""PLAY POINT — in-app scheduler (smart batch 3, owner order 1 Dec 2026).

One background task, waking every 5 minutes, that sends:

- #15 daily report DM to the admins at 07:00 Dhaka — yesterday's orders
  and revenue, plus everything still pending right now.
- #36 weekly totals post to the Payment Proof group, Sundays 21:00
  Dhaka — the last 7 days' orders, revenue, deposits and withdrawals.
- #17 pile-up alert DM to the admins when work piles up (6+ pending
  items, or anything waiting over 24 hours) — at most once per 6 hours.

Smart batch 4 adds three more jobs to the same tick:
- #40 weekly backup — Sundays 22:00 Dhaka: copy the SQLite DB into
  <db_dir>/backups/, keep the last 4 weekly copies.
- #49 scheduled announcements — every tick: announcements whose
  scheduled time arrived are posted to the Main group and activated.
- #50 birthday wishes — 07:00 Dhaka: DM every active user whose
  birthday is today (month/day), in their language.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.i18n import t
from app.models import (
    Announcement,
    DepositRequest,
    FreeAccountRequest,
    Order,
    User,
    UserMessage,
    WithdrawalRequest,
)
from app.services import admin as admin_svc
from app.services import group_posts as group_posts_svc
from app.services import reports as reports_svc
from app.utils import dhaka_now, money_str, utcnow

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
    # Audit fix (4 Dec 2026): yesterday is a DHAKA day — the old code
    # used UTC, so 00:00–05:59 Dhaka activity landed in the wrong day.
    yesterday = dhaka_now() - timedelta(days=1)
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
    # Smart batch 4 #50 — birthdays today, so the admins know who got a wish.
    today_dhaka = datetime.now(DHAKA).date()
    rows = (await session.execute(
        select(User).where(User.status == "active", User.birthday.is_not(None))
    )).scalars().all()
    names = [u.first_name or u.username or str(u.telegram_id) for u in rows
             if u.birthday is not None and u.birthday.month == today_dhaka.month
             and u.birthday.day == today_dhaka.day]
    if names:
        lines.append("")
        lines.append(f"🎂 Birthdays today: {', '.join(names)}")
    return "\n".join(lines)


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


async def _send_admins(bot, settings, text: str, session=None) -> None:
    """DM the daily report / pile-up alert to every admin — env
    ADMIN_IDS plus the admins table (owner order 1 Dec 2026)."""
    if session is not None:
        try:
            ids = await admin_svc.admin_telegram_ids(session)
        except Exception as exc:  # noqa: BLE001 - fall back to env ids
            logger.warning("scheduler: admin ids lookup failed: %s", exc)
            ids = set(settings.admin_ids)
    else:
        ids = set(settings.admin_ids)
    for tid in sorted(ids):
        try:
            await bot.send_message(tid, text)
        except Exception as exc:  # noqa: BLE001 - best effort, never crash
            logger.warning("scheduler: failed to DM admin %s: %s", tid, exc)


def _db_path(settings) -> Path | None:
    """SQLite file path from the settings URL, or None for Postgres."""
    url = settings.database_url
    if not url.startswith("sqlite"):
        return None
    return Path(url.split("sqlite+aiosqlite:///")[-1].split("?")[0])


def weekly_backup(settings, now: datetime) -> str | None:
    """#40: copy the SQLite DB into <db_dir>/backups/ and keep the last
    4 weekly copies. Returns the copy path, or None when there is
    nothing to back up (Postgres, or the file is missing).

    Audit fix (4 Dec 2026): the old shutil.copyfile took a raw copy
    of the LIVE database file — a copy taken mid-write can be torn /
    inconsistent. SQLite's online backup API reads a consistent
    snapshot instead."""
    path = _db_path(settings)
    if path is None or not path.exists():
        return None
    folder = path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"play_point-{now.strftime('%Y-%m-%d')}.db"
    import sqlite3  # noqa: PLC0415

    dest.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    keep = sorted(folder.glob("play_point-*.db"), key=lambda p: p.name)[-4:]
    for old in folder.glob("play_point-*.db"):
        if old not in keep:
            old.unlink(missing_ok=True)
    return str(dest)


async def send_birthday_wishes(bot, session, today) -> list[str]:
    """#50: DM every active user whose birthday is today (month/day
    match, year ignored). Returns the names that got a wish."""
    users = (await session.execute(
        select(User).where(User.status == "active", User.birthday.is_not(None))
    )).scalars().all()
    wished: list[str] = []
    for user in users:
        b = user.birthday
        if b is not None and b.month == today.month and b.day == today.day:
            try:
                await bot.send_message(
                    user.telegram_id, t("birthday_wish", user.language or "en"))
                wished.append(user.first_name or user.username or str(user.telegram_id))
            except Exception as exc:  # noqa: BLE001 - best effort
                logger.warning("scheduler: birthday DM failed for %s: %s", user.telegram_id, exc)
    return wished


async def send_scheduled_announcements(bot, session) -> list[str]:
    """#49: post every announcement whose scheduled time arrived to
    the Main group and activate it (so the bot menu shows it too).
    sent_at guards against double-posting."""
    due = (await session.execute(
        select(Announcement).where(
            Announcement.is_active.is_(False),
            Announcement.scheduled_at.is_not(None),
            Announcement.sent_at.is_(None),
            Announcement.scheduled_at <= utcnow(),
        )
    )).scalars().all()
    posted: list[str] = []
    for row in due:
        try:
            await bot.send_message(
                group_posts_svc.main_group_chat_id(),
                f"📢 {row.title}\n\n{row.body}")
        except Exception as exc:  # noqa: BLE001 - best effort
            logger.warning("scheduler: scheduled announcement %s failed: %s", row.id, exc)
            continue
        row.is_active = True
        row.sent_at = utcnow()
        posted.append(row.title)
    if posted:
        await session.commit()
    return posted


async def _send_group(bot, chat_id: int, text: str) -> bool:
    """Post to a group; True when it landed. Audit fix (4 Dec 2026):
    this used to swallow failures and return nothing, so the weekly
    marker was set even when the post never arrived — the whole week
    was lost with no retry."""
    try:
        await bot.send_message(chat_id, text)
        return True
    except Exception as exc:  # noqa: BLE001 - best effort, never crash
        logger.warning("scheduler: failed to post to group %s: %s", chat_id, exc)
        return False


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
            await _send_admins(bot, settings, await daily_report_text(session), session)
            await admin_svc.set_setting(session, "scheduler_last_daily_report", today)
            ran.append("daily_report")
        # #36 weekly totals — Sunday 21:00 or later (Monday catch-up),
        # once per ISO week.
        last_weekly = await admin_svc.get_setting(session, "scheduler_last_weekly", "")
        if last_weekly != week and ((now.weekday() == 6 and now.hour >= 21)
                                    or now.weekday() == 0):
            sent = await _send_group(bot, group_posts_svc.payment_proof_group_id(),
                                     await weekly_totals_text(session))
            if sent:
                # Only mark the week done when the post actually
                # landed — otherwise Monday's catch-up retries it.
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
                await _send_admins(bot, settings, text, session)
                await admin_svc.set_setting(
                    session, "scheduler_last_pileup_alert", utcnow().isoformat())
                ran.append("pileup_alert")
        # #49 scheduled announcements — every tick; sent_at guards doubles.
        posted = await send_scheduled_announcements(bot, session)
        if posted:
            ran.append("scheduled_announcements")
        # #50 birthday wishes — 07:00 or later, once per day.
        last_birthday = await admin_svc.get_setting(session, "scheduler_last_birthday", "")
        if last_birthday != today and now.hour >= 7:
            wished = await send_birthday_wishes(bot, session, now.date())
            await admin_svc.set_setting(session, "scheduler_last_birthday", today)
            if wished:
                ran.append("birthday_wishes")
        last_backup = await admin_svc.get_setting(session, "scheduler_last_backup", "")
    # #40 weekly backup — Sunday 22:00 or later (Monday catch-up),
    # once per ISO week. File copy, no DB session needed.
    if last_backup != week and ((now.weekday() == 6 and now.hour >= 22)
                               or now.weekday() == 0):
        dest = weekly_backup(settings, now)
        if dest is not None:
            async with session_factory() as session:
                await admin_svc.set_setting(session, "scheduler_last_backup", week)
            ran.append("weekly_backup")
    return ran


async def run_scheduler(bot, session_factory, settings) -> None:
    """Background task started from main(): tick every 5 minutes."""
    logger.info("Scheduler started (daily report 07:00, weekly Sun 21:00 Dhaka).")
    while True:
        try:
            ran = await tick_once(bot, session_factory, settings)
            if ran:
                logger.info("Scheduler ran: %s", ", ".join(ran))
        except Exception as exc:  # noqa: BLE001 - the loop must never die
            logger.warning("Scheduler tick failed: %s", exc)
        await asyncio.sleep(300)
