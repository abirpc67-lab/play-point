"""Smart batch 4 (owner order 1 Dec 2026): phone search, price history,
weekly auto-backup, duplicate-TrxID warning, user 360, auto-refresh,
stars, blacklist, scheduled announcements, birthday wishes, low stock.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.bot.handlers.buy import BuyStates
from app.models import (
    Announcement,
    FreeAccountRequest,
    FreeVpnStock,
    PriceChangeLog,
    UserMessage,
    UserPayoutAccount,
)
from app.services import admin as admin_svc
from app.services import payments as payments_svc
from app.services import payout_accounts as payout_svc
from app.services import products as products_svc
from app.services import scheduler as scheduler_svc
from tests.conftest import make_method, make_sell_product, make_user
from tests.test_bot_handlers import fake_state  # noqa: F401  (fixture reuse)
from tests.test_payment_proofs import (
    FakeMessage,
    _FakeBot,
    _web_client_with_bot,
)
from tests.test_scheduler import _at, _mark_done, _settings

DHAKA = ZoneInfo("Asia/Dhaka")


# ---------------------------------------------------------------- #38 price history

async def test_price_change_logged_with_old_and_new(session_factory):
    """#38: changing a price writes the old and new values to the log."""
    async with session_factory() as s:
        product = await make_sell_product(s, sell_rate="60.00")
        await products_svc.set_price(s, product.id, buy_price="50", changed_by=8502501681)
        await products_svc.set_price(s, product.id, buy_price="55", sell_rate="65",
                                     changed_by=8502501681)
        logs = (await s.execute(
            select(PriceChangeLog).order_by(PriceChangeLog.id))).scalars().all()
        # make_sell_product itself sets the first price (1 log row), then
        # the two set_price calls below add 2 more.
        assert len(logs) == 3
        assert logs[1].old_buy_price is None and str(logs[1].new_buy_price) == "50.0000"
        assert logs[1].changed_by == 8502501681
        assert str(logs[2].old_buy_price) == "50.0000"
        assert str(logs[2].new_buy_price) == "55.0000"
        assert str(logs[2].old_sell_rate) == "60.0000"
        assert str(logs[2].new_sell_rate) == "65.0000"


async def test_price_history_page_shows_log(tmp_path):
    """#38: the /price-history page lists the change with who/when."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            product = await make_sell_product(s, sell_rate="60.00")
            await products_svc.set_price(s, product.id, buy_price="50", changed_by=8502501681)
            await s.commit()
        resp = client.get("/price-history")
        assert resp.status_code == 200, resp.text
        assert "Price History" in resp.text
        assert "8502501681" in resp.text
        assert "50" in resp.text
    finally:
        await eng.dispose()


# ---------------------------------------------------------------- #37 phone search

async def test_search_by_phone_number_finds_user(tmp_path):
    """#37: searching a bKash/Nagad number finds the user who saved it
    as a payout number."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="phoneuser")
            method = await make_method(s)
            await payout_svc.set_account(s, user.id, method.id, "01326630510")
            await s.commit()
        resp = client.get("/search", params={"q": "01326630510"})
        assert resp.status_code == 200, resp.text
        assert "phoneuser" in resp.text or "771" in resp.text
    finally:
        await eng.dispose()


# ---------------------------------------------------------------- #41 duplicate TrxID

async def test_reference_used_detects_reused_trxid(session_factory):
    """#41: a TrxID used in a deposit is flagged; a fresh one is not."""
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771)
        method = await make_method(s)
        await payments_svc.create_deposit_request(s, user, method.id, "500", "AB12CD34EF")
        await s.commit()
        assert await payments_svc.reference_used(s, "AB12CD34EF") is True
        assert await payments_svc.reference_used(s, "ab12cd34ef") is True
        assert await payments_svc.reference_used(s, "ZZ99YY88XX") is False


async def test_buy_reference_warns_on_duplicate_trxid(session_factory, fake_state):
    """#41: typing an already-used TrxID in the buy flow shows the
    warning — but the flow still continues to the screenshot step."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415

    async with session_factory() as s:
        user = await make_user(s, telegram_id=771)
        method = await make_method(s)
        await payments_svc.create_deposit_request(s, user, method.id, "500", "AB12CD34EF")
        await s.commit()
    msg = FakeMessage(text="AB12CD34EF", user_id=771)
    await buy_h.buy_reference(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.screenshot
    assert any("already used" in text for text, *_ in msg.sent)


# ---------------------------------------------------------------- #42 user 360

async def test_user_detail_shows_messages_and_free_requests(tmp_path):
    """#42: the user profile shows their message history and their
    free-account requests on the same screen."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="fullview")
            product = await make_sell_product(s)
            s.add(UserMessage(user_id=user.id, telegram_id=771, text="hello admin"))
            from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
            await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "pw")
            await s.commit()
            uid = user.id
        resp = client.get(f"/users/{uid}")
        assert resp.status_code == 200, resp.text
        assert "Messages" in resp.text
        assert "hello admin" in resp.text
        assert "Free account requests" in resp.text
        assert "a@gmail.com" in resp.text
    finally:
        await eng.dispose()


# ---------------------------------------------------------------- #43 auto-refresh

async def test_overview_json_returns_cards_and_pending(tmp_path):
    """#43: /api/overview.json returns the 12 stat cards + pending count."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        resp = client.get("/api/overview.json")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "Total Users" in data["cards"]
        assert "Pending Orders" in data["cards"]
        assert isinstance(data["pending"], int)
    finally:
        await eng.dispose()


# ---------------------------------------------------------------- #47 stars, #48 blacklist, #50 birthday

async def test_user_stars_saved_and_shown(tmp_path):
    """#47: the admin sets 4 stars; the profile shows ⭐⭐⭐⭐ (4/5)."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="staruser")
            await s.commit()
            uid = user.id
        resp = client.post(f"/users/{uid}/stars", data={"stars": "4"}, follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            from app.models import User  # noqa: PLC0415
            saved = await s.get(User, uid)
            assert saved.stars == 4
        resp = client.get(f"/users/{uid}")
        assert "⭐⭐⭐⭐" in resp.text
    finally:
        await eng.dispose()


async def test_user_blacklist_suspends_in_one_tap(tmp_path):
    """#48: the Blacklist button suspends the user and audits it."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            user = await make_user(s, telegram_id=771, username="badactor")
            await s.commit()
            uid = user.id
        resp = client.post(f"/users/{uid}/blacklist", follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            from app.models import ActivityLog, User  # noqa: PLC0415
            saved = await s.get(User, uid)
            assert saved.status == "suspended"
            logs = (await s.execute(
                select(ActivityLog).where(ActivityLog.action == "user.suspend")
            )).scalars().all()
            assert any("Blacklisted" in (row.details or "") for row in logs)
    finally:
        await eng.dispose()


async def test_birthday_wish_sent_on_the_day(session_factory):
    """#50: at 07:00 the user whose birthday is today gets a DM."""
    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771, username="birthdaykid")
        user.birthday = date(2000, 12, 1)
        await s.commit()
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 7, 30))
    assert "birthday_wishes" in ran
    assert any(chat == 771 and "Birthday" in text for chat, text in fake.sent)
    # Second tick the same day: no second wish.
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 8, 0))
    assert "birthday_wishes" not in ran
    assert sum(1 for chat, _ in fake.sent if chat == 771) == 1


async def test_no_birthday_wish_on_other_days(session_factory):
    """#50: a birthday on another date gets no wish."""
    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)
    async with session_factory() as s:
        user = await make_user(s, telegram_id=771, username="notyet")
        user.birthday = date(2000, 5, 10)
        await s.commit()
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 7, 30))
    assert "birthday_wishes" not in ran
    assert not any(chat == 771 for chat, _ in fake.sent)


# ---------------------------------------------------------------- #49 scheduled announcements

async def test_scheduled_announcement_posts_at_its_time(session_factory):
    """#49: an announcement whose time arrived is posted to the Main
    group and activated; a future one is left alone."""
    fake = _FakeBot()
    today = datetime(2026, 12, 1, tzinfo=DHAKA)  # a Tuesday
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-01",
                     scheduler_last_birthday="2026-12-01")
    # NOTE (2 Dec 2026): send_scheduled_announcements compares against the
    # REAL clock (utcnow), not the tick's simulated now — so the "future"
    # announcement must be future relative to the real clock too, or this
    # test starts failing the day after its fixed date passes.
    from app.utils import utcnow as _utcnow  # noqa: PLC0415
    async with session_factory() as s:
        s.add(Announcement(title="Flash sale", body="50% off today",
                           is_active=False,
                           scheduled_at=datetime(2026, 12, 1, 5, 0, tzinfo=DHAKA),
                           created_by=8502501681))
        s.add(Announcement(title="Later", body="not yet",
                           is_active=False,
                           scheduled_at=_utcnow() + timedelta(hours=2),
                           created_by=8502501681))
        await s.commit()
    ran = await scheduler_svc.tick_once(fake, session_factory, _settings(), _at(today, 12, 0))
    assert ran == ["scheduled_announcements"]
    assert any(chat == -5362892194 and "Flash sale" in text for chat, text in fake.sent)
    assert not any("Later" in text for _, text in fake.sent)
    async with session_factory() as s:
        rows = (await s.execute(select(Announcement))).scalars().all()
        flash = next(r for r in rows if r.title == "Flash sale")
        later = next(r for r in rows if r.title == "Later")
        assert flash.is_active is True and flash.sent_at is not None
        assert later.is_active is False and later.sent_at is None


async def test_announcement_add_with_schedule_stays_hidden(tmp_path):
    """#49: adding with a future time creates an inactive row that the
    scheduler will post later."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        resp = client.post("/announcements/add",
                           data={"title": "Tonight", "body": "deal at 8",
                                 "scheduled_at": "2026-12-02T20:00"},
                           follow_redirects=False)
        assert resp.status_code == 303, resp.text
        async with factory() as s:
            row = (await s.execute(
                select(Announcement).where(Announcement.title == "Tonight")
            )).scalars().first()
            assert row is not None
            assert row.is_active is False
            assert row.scheduled_at is not None
            assert row.sent_at is None
    finally:
        await eng.dispose()


# ---------------------------------------------------------------- #40 weekly backup

def test_weekly_backup_copies_and_keeps_last_four(tmp_path):
    """#40: the backup copies the DB file and prunes older copies to 4."""
    import sqlite3  # noqa: PLC0415

    db_file = tmp_path / "play_point.db"
    # Audit fix (4 Dec 2026): the backup now uses SQLite's online
    # backup API (consistent snapshot), so the source must be a real
    # SQLite database, not arbitrary bytes.
    src = sqlite3.connect(db_file)
    src.execute("CREATE TABLE t (x TEXT)")
    src.execute("INSERT INTO t VALUES ('hello')")
    src.commit()
    src.close()
    folder = tmp_path / "backups"
    folder.mkdir()
    for old in ("2026-11-08", "2026-11-15", "2026-11-22", "2026-11-29"):
        (folder / f"play_point-{old}.db").write_bytes(b"old")
    settings = SimpleNamespace(
        database_url=f"sqlite+aiosqlite:///{db_file}", admin_ids=[8502501681])
    dest = scheduler_svc.weekly_backup(settings, datetime(2026, 12, 6, 22, 5, tzinfo=DHAKA))
    assert dest is not None and Path(dest).exists()
    check = sqlite3.connect(dest)
    assert check.execute("SELECT x FROM t").fetchone() == ("hello",)
    check.close()
    kept = sorted(p.name for p in folder.glob("play_point-*.db"))
    assert kept == ["play_point-2026-11-15.db", "play_point-2026-11-22.db",
                    "play_point-2026-11-29.db", "play_point-2026-12-06.db"]


async def test_weekly_backup_runs_on_sunday_22(session_factory, tmp_path):
    """#40: the Sunday 22:00 tick takes the backup once per ISO week."""
    import sqlite3  # noqa: PLC0415

    db_file = tmp_path / "play_point.db"
    # Real SQLite DB — the backup API needs one (audit fix 4 Dec 2026).
    src = sqlite3.connect(db_file)
    src.execute("CREATE TABLE t (x TEXT)")
    src.execute("INSERT INTO t VALUES ('hello')")
    src.commit()
    src.close()
    settings = SimpleNamespace(
        database_url=f"sqlite+aiosqlite:///{db_file}", admin_ids=[8502501681])
    sunday = datetime(2026, 12, 6, tzinfo=DHAKA)  # a Sunday
    assert sunday.weekday() == 6
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-06",
                     scheduler_last_birthday="2026-12-06",
                     scheduler_last_weekly="2026-W49")
    fake = _FakeBot()
    ran = await scheduler_svc.tick_once(fake, session_factory, settings, _at(sunday, 22, 5))
    assert "weekly_backup" in ran
    assert (tmp_path / "backups" / "play_point-2026-12-06.db").exists()
    ran = await scheduler_svc.tick_once(fake, session_factory, settings, _at(sunday, 23, 0))
    assert "weekly_backup" not in ran


# ---------------------------------------------------------------- #51 low stock

async def test_low_stock_alert_on_overview(tmp_path):
    """#51: when the free-item stock table has rows but none available,
    the overview shows an out-of-stock alert."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            s.add(FreeVpnStock(item_key="avira_phantom_vpn",
                               account="a@gmail.com:pw", status="claimed",
                               claimed_by_telegram_id=771))
            await s.commit()
        resp = client.get("/")
        assert resp.status_code == 200, resp.text
        assert "out of stock" in resp.text
    finally:
        await eng.dispose()


async def test_price_history_link_in_sidebar(tmp_path):
    """Regression: every MODULES entry must appear in the sidebar.
    Price History was in MODULES but missing from base.html's
    hardcoded nav_groups, so the page existed but had no menu link
    (caught by a live dashboard check 1 Dec 16:43)."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        resp = client.get("/")
        assert resp.status_code == 200, resp.text
        assert 'href="/price-history"' in resp.text
        assert "Price History" in resp.text
    finally:
        await eng.dispose()
