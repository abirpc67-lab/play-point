"""PLAY POINT — web admin dashboard (FastAPI + Jinja2).

Runs on localhost only (default 127.0.0.1:8000). Admins sign in with their
Telegram ID; identity is checked against the admins table / ADMIN_IDS.
Every number on every page comes from live database queries — nothing is
hard-coded or invented.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from app.bot.handlers.common import ask_user_for_code, ask_user_for_new_password
from app.config import Settings
from app.models import (
    ActivityLog,
    Admin,
    AdminRole,
    Announcement,
    BroadcastLog,
    CancellationRequest,
    Coupon,
    DepositRequest,
    FreeAccountRequest,
    FreeVpnStock,
    Notification,
    Order,
    OrderStatusHistory,
    PaymentMethod,
    PriceChangeLog,
    Product,
    ProductPrice,
    Receipt,
    Role,
    SupportTicket,
    SystemSetting,
    Transaction,
    User,
    UserMessage,
    UserPayoutAccount,
    Wallet,
    WalletLedger,
    WithdrawalRequest,
)
from app.security import AlreadyProcessedError, ValidationError
from app.services import admin as admin_svc
from app.services import broadcast as broadcast_svc
from app.services import free_accounts as free_acct_svc
from app.services import group_posts as group_posts_svc
from app.services import messages as messages_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import payout_accounts as payout_svc
from app.services import products as products_svc
from app.services import proofs as proofs_svc
from app.services import ready_messages as ready_svc
from app.services import reports as reports_svc
from app.services import users as users_svc
from app.services import wallet as wallet_svc
from app.i18n import t
from app.utils import dhaka_now, mask_account, money_str, utcnow

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

logger = logging.getLogger(__name__)


def _static_version() -> str:
    """Content hash of the dashboard's static files, used as a
    cache-busting query param (?v=...) on /static/app.js + style.css.

    Root cause of the 2 Dec 2026 toggle bug: the files are served with
    no Cache-Control, so a browser that cached the pre-toggle app.js
    kept running stale JS against new HTML — the button existed but
    toggleLang() was undefined, the click threw, `return false` never
    ran and the URL just gained '#'. Hashing the content means every
    deploy (any static change) forces a fresh download."""
    import hashlib  # noqa: PLC0415

    h = hashlib.sha1()
    for name in ("app.js", "style.css"):
        p = Path(__file__).parent / "static" / name
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:8]


STATIC_VERSION = _static_version()

MODULES = [
    ("Overview", "/", "🏠"),
    ("Users", "/users", "👥"),
    ("Messages", "/messages", "💬"),
    ("Ready Messages", "/ready-messages", "📩"),
    ("Orders", "/orders", "📋"),
    ("Buy Orders", "/orders/buy", "🛒"),
    ("Sell Orders", "/orders/sell", "💸"),
    ("Quick Sell Orders", "/orders/quick-sell", "⚡"),
    ("Free Accounts", "/free-accounts", "🎮"),
    ("Wallet", "/wallet", "👛"),
    ("Deposits", "/deposits", "⬇️"),
    ("Withdrawals", "/withdrawals", "⬆️"),
    ("Payout Queue", "/payout-queue", "💸"),
    ("Payment Methods", "/payment-methods", "💳"),
    ("Products", "/products", "📦"),
    ("Pricing", "/pricing", "💰"),
    ("Price History", "/price-history", "📜"),
    ("Transactions", "/transactions", "🧾"),
    ("Cancellations", "/cancellations", "🚫"),
    ("Announcements", "/announcements", "📢"),
    ("Broadcast", "/broadcast", "📣"),
    ("Support", "/support", "🎫"),
    ("Reports & Analytics", "/reports", "📊"),
    ("Top Customers", "/top-customers", "🏆"),
    ("Activity Log", "/activity", "📜"),
    ("Admin Roles", "/roles", "🔑"),
    ("Notification Settings", "/notifications", "🔔"),
    ("System Settings", "/system", "⚙️"),
    ("Security Logs", "/security-logs", "🛡️"),
    ("Database Backup", "/backup", "💾"),
]


_DHAKA = ZoneInfo("Asia/Dhaka")


def _fmt(value) -> str:
    """All dashboard dates show in Dhaka time (owner order 2 Dec 2026 —
    the stored datetimes are UTC, naive from SQLite)."""
    if value is None:
        return "—"
    if hasattr(value, "strftime"):
        return _as_aware(value).astimezone(_DHAKA).strftime("%Y-%m-%d %H:%M")
    return str(value)


# Plain-language status labels (owner order 2 Dec 2026 — the other admin
# must understand every page at a glance, no jargon, no raw codes).
_STATUS_TEXT = {
    "pending": "⏳ Pending — waiting for admin",
    "under_review": "👀 Under review",
    "approved": "✅ Approved",
    "completed": "✔️ Completed",
    "rejected": "❌ Rejected",
    "cancelled": "🚫 Cancelled",
    "cancellation_requested": "↩️ Cancellation requested",
}


def _status_text(status: str | None) -> str:
    return _STATUS_TEXT.get(status or "", status or "—")


def _user_label(user) -> str:
    """One simple user line for every detail page: name + @username."""
    if user is None:
        return "—"
    name = user.first_name or "—"
    return f"{name} (@{user.username or user.telegram_id})"


def _as_aware(value):
    """SQLite returns naive datetimes even for timezone=True columns —
    attach UTC so comparisons with utcnow() never raise TypeError."""
    if value is None:
        return None
    return value if getattr(value, "tzinfo", None) else value.replace(tzinfo=timezone.utc)


def _waiting_str(value) -> str:
    """How long something has been waiting: '5m', '3h 20m', '2d 5h'.
    Smart-dashboard batch 1 (owner order 1 Dec 2026): every pending item
    shows its waiting time so the oldest gets handled first."""
    if value is None:
        return "—"
    now = utcnow()
    dt = _as_aware(value)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h {secs % 3600 // 60}m"
    return f"{secs // 86400}d {secs % 86400 // 3600}h"


def _waiting_24h_cutoff():
    return utcnow() - timedelta(hours=24)


async def _duplicate_refs(session) -> set[str]:
    """Payment references (TrxIDs) used on more than one record
    (smart batch 2 #22): the same TrxID paying twice is the classic
    double-spend fraud signal — flag it everywhere it appears."""
    from collections import Counter  # noqa: PLC0415

    refs = []
    refs += [r for (r,) in (await session.execute(
        select(DepositRequest.payment_reference)
        .where(DepositRequest.payment_reference.is_not(None))
    )).all()]
    refs += [r for (r,) in (await session.execute(
        select(Order.payment_reference)
        .where(Order.payment_reference.is_not(None))
    )).all()]
    return {ref for ref, n in Counter(r for r in refs if r).items() if n > 1}


def _table(title: str, columns: list[tuple[str, str]], rows: list[dict]) -> dict:
    return {"title": title, "columns": columns, "rows": rows,
            # List pages with a date column get the Dhaka-time note
            # (owner order 2 Dec 2026 — dates must say which zone).
            "show_time_note": any(k in ("created", "when") for k, _ in columns)}


def _safe_next(next_url: str) -> str:
    """Return an internal dashboard path to redirect back to after a
    list-page action, or "" when the value is missing/unsafe.

    List forms post a hidden ``next`` field (the list they sit on) so the
    admin stays on the list after approving/rejecting instead of being
    dropped on the detail page. Only same-site paths are accepted.
    """
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return ""


def _with_param(url: str, key: str, value: str) -> str:
    """Append ?key=value (or &key=value) to a dashboard URL."""
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{key}={quote_plus(value)}"


def _list_action_buttons(approve_url: str | None, reject_url: str | None, list_url: str) -> dict:
    """Row fields for the list-page Approve/Reject buttons.

    Callers pass the URLs only for pending items; otherwise None and the
    template shows "—". ``actions`` is the display column; the template
    renders the two POST forms from the URL fields.
    """
    return {
        "actions": "",
        "approve_url": approve_url,
        "reject_url": reject_url,
        "list_url": list_url,
    }


def create_admin_app(session_factory, settings: Settings, bot=None) -> FastAPI:
    """Build the dashboard app.

    ``bot`` is the aiogram Bot running in the same process (main.py passes
    it in). Web approve/reject decisions notify the user on Telegram,
    exactly like the /admin panel does. ``bot=None`` (tests, web-only mode)
    simply skips notifications.
    """
    app = FastAPI(title="PLAY POINT — Admin Dashboard", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

    async def _notify_user(user_id: int, text: str) -> None:
        """Best-effort Telegram DM to a user about an admin decision.

        Parity with /admin: users hear about approvals/rejections. Never
        raises — a failed send must not break the admin action.
        """
        if bot is None:
            return
        try:
            async with session_factory() as session:
                user = await session.get(User, user_id)
                if user is None:
                    return
                telegram_id = user.telegram_id
            await bot.send_message(telegram_id, text)
        except Exception:
            logger.warning("web notify failed for user %s", user_id, exc_info=True)

    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        if request.url.path in ("/login", "/health") or request.url.path.startswith("/static"):
            return await call_next(request)
        if not request.session.get("admin_tid"):
            return RedirectResponse("/login", status_code=303)
        return await call_next(request)

    # SessionMiddleware is added AFTER the auth middleware on purpose:
    # Starlette runs middleware in reverse order of addition, so the
    # session middleware must be added last to run FIRST (otherwise
    # request.session is unavailable inside auth_middleware).
    app.add_middleware(SessionMiddleware, secret_key=settings.web_secret_key)

    async def admin_tid(request: Request) -> int:
        tid = request.session.get("admin_tid")
        if not tid:
            raise HTTPException(status_code=303, headers={"Location": "/login"})
        return int(tid)

    async def require_perm(request: Request, code: str) -> int:
        tid = await admin_tid(request)
        async with session_factory() as session:
            if not await admin_svc.has_permission(session, tid, code):
                raise HTTPException(status_code=403, detail=f"missing permission: {code}")
        return tid

    def render(request: Request, template: str, status_code: int = 200, **ctx):
        # Success/error banners from list-action redirects (?msg= / ?error=).
        # An explicitly passed value always wins over the query param.
        ctx.setdefault("msg", request.query_params.get("msg", ""))
        ctx.setdefault("error", request.query_params.get("error", ""))
        ctx.setdefault("modules", MODULES)
        ctx.setdefault("static_version", STATIC_VERSION)
        ctx.setdefault("admin_tid", request.session.get("admin_tid"))
        return TEMPLATES.TemplateResponse(request, template, ctx, status_code=status_code)

    # ---------------------------------------------------------------- health / login
    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "play-point-admin"}

    @app.get("/api/nav-badges")
    async def nav_badges(request: Request):
        """Pending counts for the sidebar pills (v3). Best effort — any
        failure returns empty badges, never an error page."""
        if not request.session.get("admin_tid"):
            return {}
        badges: dict[str, int] = {}
        try:
            async with session_factory() as session:
                for url, stmt in {
                    "/orders": select(func.count()).select_from(Order).where(
                        Order.status.in_(("pending", "under_review"))),
                    "/deposits": select(func.count()).select_from(DepositRequest).where(
                        DepositRequest.status == "pending"),
                    "/withdrawals": select(func.count()).select_from(WithdrawalRequest).where(
                        WithdrawalRequest.status == "pending"),
                    "/free-accounts": select(func.count()).select_from(FreeAccountRequest).where(
                        FreeAccountRequest.status == "pending"),
                    "/messages": select(func.count()).select_from(UserMessage).where(
                        UserMessage.is_read.is_(False)),
                }.items():
                    n = (await session.execute(stmt)).scalar_one()
                    if n:
                        badges[url] = int(n)
        except Exception:
            logger.warning("nav badges failed", exc_info=True)
        return badges

    @app.get("/api/overview.json")
    async def overview_json(request: Request):
        """Smart batch 4 #43 — live numbers for the overview auto-refresh:
        the 12 stat-card values by label, plus the total pending count.
        The JS poller updates the cards in place and reloads the page
        only when the pending count changed (so the attention list,
        which is server-rendered, stays fresh too)."""
        if not request.session.get("admin_tid"):
            return {}
        async with session_factory() as session:
            stats = await admin_svc.admin_stats(session)
            pending = (stats["pending_orders"] + stats["pending_deposits"]
                       + stats["pending_withdrawals"])
            fas = (await session.execute(
                select(func.count()).select_from(FreeAccountRequest).where(
                    FreeAccountRequest.status == "pending"))).scalar_one()
            unread = (await session.execute(
                select(func.count()).select_from(UserMessage).where(
                    UserMessage.is_read.is_(False)))).scalar_one()
            pending += int(fas) + int(unread)
        cards = {
            "Total Users": stats["users"],
            "Active Users": stats["active_users"],
            "Total Orders": stats["orders"],
            "Pending Orders": stats["pending_orders"],
            "Completed Orders": stats["completed_orders"],
            "Buy Orders": stats["buy_orders"],
            "Sell Orders": stats["sell_orders"],
            "Pending Deposits": stats["pending_deposits"],
            "Pending Withdrawals": stats["pending_withdrawals"],
            "Total Credits (BDT)": stats["total_credits"],
            "Total Debits (BDT)": stats["total_debits"],
            "Orders Today": stats["daily_orders"],
        }
        return {"cards": cards, "pending": pending}

    def _csv_response(filename: str, header: list[str], rows: list[list]) -> Response:
        """Download a list as a CSV file (v3 export buttons)."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(header)
        writer.writerows(rows)
        return Response(
            content=buf.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/orders/export")
    async def orders_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, limit=500)
        return _csv_response("orders.csv",
            ["order_number", "kind", "category", "quantity", "total_bdt",
             "payout_bdt", "status", "user_id", "created"],
            [[o.order_number, o.kind, o.category, str(o.quantity),
              str(o.total_amount), str(o.payout_amount or ""),
              o.status, o.user_id, _fmt(o.created_at)] for o in orders])

    @app.get("/users/export")
    async def users_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            users = await users_svc.list_users(session, limit=500)
        return _csv_response("users.csv",
            ["telegram_id", "username", "name", "language", "status", "joined"],
            [[u.telegram_id, u.username or "", u.first_name or "",
              u.language, u.status, _fmt(u.created_at)] for u in users])

    @app.get("/transactions/export")
    async def transactions_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            txns = await wallet_svc.list_transactions(session, limit=500)
        return _csv_response("transactions.csv",
            ["transaction_id", "user_id", "kind", "amount_bdt", "status", "created"],
            [[t.transaction_id, t.user_id, t.kind, str(t.amount),
              t.status, _fmt(t.created_at)] for t in txns])

    @app.get("/deposits/export")
    async def deposits_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = (await session.execute(
                select(DepositRequest).order_by(DepositRequest.id.desc()).limit(500)
            )).scalars().all()
        return _csv_response("deposits.csv",
            ["id", "user_id", "method_id", "amount_bdt", "reference", "status", "created"],
            [[d.id, d.user_id, d.payment_method_id, str(d.amount),
              d.payment_reference or "", d.status, _fmt(d.created_at)] for d in rows_db])

    @app.get("/withdrawals/export")
    async def withdrawals_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = (await session.execute(
                select(WithdrawalRequest).order_by(WithdrawalRequest.id.desc()).limit(500)
            )).scalars().all()
        return _csv_response("withdrawals.csv",
            ["id", "user_id", "method_id", "amount_bdt", "account", "status", "created"],
            [[w.id, w.user_id, w.payment_method_id, str(w.amount),
              w.account_number or "", w.status, _fmt(w.created_at)] for w in rows_db])

    @app.get("/free-accounts/export")
    async def free_accounts_export(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = await free_acct_svc.list_requests(session, limit=500)
        return _csv_response("free-accounts.csv",
            ["id", "user_id", "country_id", "email", "status", "created"],
            [[f"FA-{r.id}", r.user_id, r.product_id or "", r.email,
              r.status, _fmt(r.created_at)] for r in rows_db])

    @app.get("/proofs/{filename}")
    async def proof_file(request: Request, filename: str):
        """Serve a payment screenshot (admin login required — the auth
        middleware redirects anonymous users to /login). Only filenames
        the proof service generates are served; anything else is a 404."""
        await admin_tid(request)
        if not proofs_svc.is_proof_filename(filename):
            raise HTTPException(404, "proof not found")
        path = proofs_svc.proof_dir() / filename
        if not path.is_file():
            raise HTTPException(404, "proof not found")
        return FileResponse(str(path))

    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        return render(request, "login.html", title="Admin Login")

    @app.post("/login")
    async def login_submit(request: Request, telegram_id: str = Form(...)):
        try:
            tid = int(telegram_id.strip())
        except ValueError:
            return render(request, "login.html", title="Admin Login", error="Enter a numeric Telegram ID.")
        async with session_factory() as session:
            if not await admin_svc.is_admin(session, tid):
                return render(request, "login.html", title="Admin Login", error="This Telegram ID is not an admin.")
        request.session["admin_tid"] = tid
        return RedirectResponse("/", status_code=303)

    @app.get("/logout")
    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    # ---------------------------------------------------------------- overview
    @app.get("/", response_class=HTMLResponse)
    async def overview(request: Request):
        async with session_factory() as session:
            stats = await admin_svc.admin_stats(session)
            recent = await orders_svc.search_orders(session, limit=8)
            for o in recent:
                # Friendly status text for the overview table (the badge
                # class still comes from the raw status).
                o.status_text = _status_text(o.status)
            now = dhaka_now()
            daily = await reports_svc.daily_report(session, now)
            monthly = await reports_svc.monthly_report(session, now.year, now.month)
            # Pending attention: EVERYTHING waiting — orders, deposits,
            # withdrawals, cancellations, free-account requests AND unread
            # user messages — oldest first, each with its waiting time, so
            # the admin always handles the longest-waiting item first.
            # (Smart batch 1, owner order 1 Dec 2026.)
            attention_raw: list[tuple] = []
            pending_orders = (await session.execute(
                select(Order).where(Order.status.in_(["pending", "under_review"]))
                .order_by(Order.id.asc())
            )).scalars().all()
            for o in pending_orders:
                attention_raw.append((o.created_at, {
                    "kind": "Order", "title": o.order_number,
                    "subtitle": f"{o.kind} • {money_str(o.total_amount)} BDT • ⏳ {_waiting_str(o.created_at)}",
                    "amount": f"{money_str(o.total_amount)} BDT",
                    "detail_url": f"/orders/{o.id}",
                    "proof_url": f"/proofs/{o.payment_proof_path}" if o.payment_proof_path else None,
                    "approve_url": f"/orders/{o.id}/approve",
                    "reject_url": f"/orders/{o.id}/reject",
                }))
            pending_deps = (await session.execute(
                select(DepositRequest).where(DepositRequest.status == "pending")
                .order_by(DepositRequest.id.asc())
            )).scalars().all()
            for d in pending_deps:
                attention_raw.append((d.created_at, {
                    "kind": "Deposit", "title": f"Deposit #{d.id}",
                    "subtitle": f"ref {d.payment_reference or '—'} • ⏳ {_waiting_str(d.created_at)}",
                    "amount": f"{money_str(d.amount)} BDT",
                    "detail_url": f"/deposits/{d.id}",
                    "proof_url": f"/proofs/{d.payment_proof_path}" if d.payment_proof_path else None,
                    "approve_url": f"/deposits/{d.id}/approve",
                    "reject_url": f"/deposits/{d.id}/reject",
                }))
            pending_wds = (await session.execute(
                select(WithdrawalRequest).where(WithdrawalRequest.status == "pending")
                .order_by(WithdrawalRequest.id.asc())
            )).scalars().all()
            for w in pending_wds:
                attention_raw.append((w.created_at, {
                    "kind": "Withdrawal", "title": f"Withdrawal #{w.id}",
                    "subtitle": f"{mask_account(w.account_number)} • ⏳ {_waiting_str(w.created_at)}",
                    "amount": f"{money_str(w.amount)} BDT",
                    "detail_url": f"/withdrawals/{w.id}",
                    "proof_url": None,
                    "approve_url": f"/withdrawals/{w.id}/approve",
                    "reject_url": f"/withdrawals/{w.id}/reject",
                }))
            pending_reqs = (await session.execute(
                select(CancellationRequest).where(CancellationRequest.status == "pending")
                .order_by(CancellationRequest.id.asc())
            )).scalars().all()
            for r in pending_reqs:
                order = await session.get(Order, r.order_id)
                attention_raw.append((r.created_at, {
                    "kind": "Cancellation", "title": f"Cancellation #{r.id}",
                    "subtitle": f"Order {order.order_number if order else f'#{r.order_id}'} • {(r.reason or '')[:40]} • ⏳ {_waiting_str(r.created_at)}",
                    "amount": "—",
                    "detail_url": f"/cancellations/{r.id}",
                    "proof_url": f"/proofs/{order.payment_proof_path}" if order and order.payment_proof_path else None,
                    "approve_url": f"/cancellations/{r.id}/approve",
                    "reject_url": f"/cancellations/{r.id}/reject",
                }))
            pending_fas = (await session.execute(
                select(FreeAccountRequest).where(FreeAccountRequest.status == "pending")
                .order_by(FreeAccountRequest.id.asc())
            )).scalars().all()
            for fa in pending_fas:
                fa_user = await session.get(User, fa.user_id)
                attention_raw.append((fa.created_at, {
                    "kind": "Free Account", "title": f"FA-{fa.id}",
                    "subtitle": f"@{fa_user.username or fa_user.telegram_id} • {fa.email} • ⏳ {_waiting_str(fa.created_at)}",
                    "amount": "FREE",
                    "detail_url": f"/free-accounts/{fa.id}",
                    "proof_url": None,
                    # Audit fix (4 Dec 2026): Approve was live before
                    # logout even though the detail page says it only
                    # opens after logout — tapping it just errored.
                    "approve_url": f"/free-accounts/{fa.id}/approve" if fa.logged_out else None,
                    "reject_url": f"/free-accounts/{fa.id}/reject",
                }))
            unread = (await session.execute(
                select(UserMessage.user_id, func.count(UserMessage.id).label("n"),
                       func.max(UserMessage.created_at).label("last_at"))
                .where(UserMessage.is_read.is_(False))
                .group_by(UserMessage.user_id)
                .order_by(func.max(UserMessage.created_at).asc())
            )).all()
            for row in unread:
                u = await session.get(User, row.user_id)
                attention_raw.append((row.last_at, {
                    "kind": "💬 Unread message", "title": f"@{u.username or u.telegram_id}" if u else f"User {row.user_id}",
                    "subtitle": f"{row.n} unread message(s) • ⏳ {_waiting_str(row.last_at)}",
                    "amount": f"💬 {row.n}",
                    "detail_url": f"/messages/{row.user_id}",
                    "proof_url": None,
                    "approve_url": None,
                    "reject_url": None,
                }))
            # Smart batch 4 #51 — low stock alert: the free-item stock
            # table has rows but nothing left to give away. Sorted first
            # (datetime.min) because it is an alert, not a waiting item.
            # (The Avira flow is a link, not stock — with 0 stock rows
            # this never fires, which is correct: nothing to alert on.)
            stock_total = (await session.execute(
                select(func.count()).select_from(FreeVpnStock))).scalar_one()
            stock_avail = (await session.execute(
                select(func.count()).select_from(FreeVpnStock).where(
                    FreeVpnStock.status == "available"))).scalar_one()
            if stock_total > 0 and stock_avail == 0:
                attention_raw.append((datetime.min.replace(tzinfo=timezone.utc), {
                    "kind": "⚠️ Stock", "title": "Free item out of stock",
                    "subtitle": "Avira Phantom VPN — no accounts left to give away",
                    "amount": "0 left",
                    "detail_url": "/free-accounts",
                    "proof_url": None,
                    "approve_url": None,
                    "reject_url": None,
                }))
            attention_raw.sort(key=lambda pair: _as_aware(pair[0]) or datetime.min.replace(tzinfo=timezone.utc))
            attention = [item for _, item in attention_raw[:15]]
        cards = [
            ("Total Users", stats["users"]),
            ("Active Users", stats["active_users"]),
            ("Total Orders", stats["orders"]),
            ("Pending Orders", stats["pending_orders"]),
            ("Completed Orders", stats["completed_orders"]),
            ("Buy Orders", stats["buy_orders"]),
            ("Sell Orders", stats["sell_orders"]),
            ("Pending Deposits", stats["pending_deposits"]),
            ("Pending Withdrawals", stats["pending_withdrawals"]),
            ("Total Credits (BDT)", stats["total_credits"]),
            ("Total Debits (BDT)", stats["total_debits"]),
            ("Orders Today", stats["daily_orders"]),
        ]
        revenue = {
            "today_orders": daily["orders"],
            "today_revenue": daily["completed_volume_bdt"],
            "month_orders": monthly["orders"],
            "month_revenue": monthly["completed_volume_bdt"],
        }
        # Weekly revenue chart (smart batch 1): approved/completed order
        # totals per day for the last 7 days, oldest day first.
        week_start = utcnow() - timedelta(days=7)
        week_orders = (await session.execute(
            select(Order).where(
                Order.status.in_(["approved", "completed"]),
                Order.created_at >= week_start,
            )
        )).scalars().all()
        weekly: list[dict] = []
        for back in range(6, -1, -1):
            day = (utcnow() - timedelta(days=back)).date()
            total = sum(
                (o.total_amount for o in week_orders
                 if o.created_at and o.created_at.date() == day),
                Decimal("0"),
            )
            weekly.append({"label": day.strftime("%a %d"), "value": total})
        return render(request, "dashboard.html", title="Overview", cards=cards, recent=recent,
                      attention=attention, revenue=revenue, weekly=weekly)

    @app.get("/search", response_class=HTMLResponse)
    async def global_search(request: Request, q: str = ""):
        """One search box for everything (smart batch 1): orders by
        PP-number or TrxID, users by name / @username / Telegram ID,
        deposits by TrxID, withdrawals by account number. Bangla text
        matches too (ilike on the stored text)."""
        await admin_tid(request)
        query = (q or "").strip()
        results = {"orders": [], "users": [], "deposits": [], "withdrawals": []}
        if query:
            async with session_factory() as session:
                results["orders"] = await orders_svc.search_orders(session, query=query, limit=10)
                results["users"] = await users_svc.list_users(session, search=query, limit=10)
                like = f"%{query}%"
                results["deposits"] = (await session.execute(
                    select(DepositRequest).where(DepositRequest.payment_reference.ilike(like))
                    .order_by(DepositRequest.id.desc()).limit(10))).scalars().all()
                results["withdrawals"] = (await session.execute(
                    select(WithdrawalRequest).where(WithdrawalRequest.account_number.ilike(like))
                    .order_by(WithdrawalRequest.id.desc()).limit(10))).scalars().all()
                if query.isdigit():
                    direct = await users_svc.get_user_by_telegram(session, int(query))
                    if direct is not None and all(u.id != direct.id for u in results["users"]):
                        results["users"] = [direct, *results["users"]]
                    # Smart batch 4 #37 — phone-number search: a payout
                    # number or a withdrawal account number belongs to a
                    # user, so those users surface in the results too.
                    if len(query) >= 6:
                        payout_ids = (await session.execute(
                            select(UserPayoutAccount.user_id).where(
                                UserPayoutAccount.account_number.ilike(like))
                        )).scalars().all()
                        wd_ids = (await session.execute(
                            select(WithdrawalRequest.user_id).where(
                                WithdrawalRequest.account_number.ilike(like))
                        )).scalars().all()
                        seen = {u.id for u in results["users"]}
                        for uid in [*payout_ids, *wd_ids]:
                            if uid not in seen:
                                u = await session.get(User, uid)
                                if u is not None:
                                    results["users"].append(u)
                                    seen.add(uid)
        return render(request, "search.html", title="Search", q=query, **results)

    @app.get("/top-customers", response_class=HTMLResponse)
    async def top_customers(request: Request):
        """Top customers by total volume (smart batch 1): buy total +
        sell payout across approved/completed orders, best first."""
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, limit=500)
            totals: dict[int, dict] = {}
            for o in orders:
                if o.status not in ("approved", "completed"):
                    continue
                entry = totals.setdefault(
                    o.user_id, {"buy": Decimal("0"), "sell": Decimal("0"), "count": 0})
                if o.kind == "buy":
                    entry["buy"] += o.total_amount or Decimal("0")
                elif o.kind in ("sell", "quick_sell"):
                    entry["sell"] += o.payout_amount or Decimal("0")
                entry["count"] += 1
            rows = []
            ranked = sorted(totals.items(),
                            key=lambda kv: kv[1]["buy"] + kv[1]["sell"], reverse=True)[:20]
            for user_id, entry in ranked:
                user = await session.get(User, user_id)
                rows.append({
                    "user": f"@{user.username or user.telegram_id}" if user else f"#{user_id}",
                    "telegram_id": user.telegram_id if user else "—",
                    "orders": str(entry["count"]),
                    "buy_total": money_str(entry["buy"]),
                    "sell_payout": money_str(entry["sell"]),
                    "total": money_str(entry["buy"] + entry["sell"]),
                    "url": f"/users/{user_id}",
                })
        return render(request, "table.html", **_table(
            "Top Customers", [("user", "User"), ("telegram_id", "Telegram ID"),
                             ("orders", "Orders"), ("buy_total", "Buy total BDT"),
                             ("sell_payout", "Sell payout BDT"), ("total", "Total BDT")], rows))

    @app.get("/activity", response_class=HTMLResponse)
    async def activity_log(request: Request):
        """Admin activity log (smart batch 1): who approved / rejected /
        changed what, newest first. Written by admin_svc.audit()."""
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = (await session.execute(
                select(ActivityLog).order_by(ActivityLog.id.desc()).limit(100)
            )).scalars().all()
            rows = [{
                "when": _fmt(r.created_at),
                "admin": str(r.user_id or "—"),
                "action": r.action,
                "details": r.details or "—",
            } for r in rows_db]
        return render(request, "table.html", **_table(
            "Activity Log", [("when", "When"), ("admin", "Admin"), ("action", "Action"),
                            ("details", "Details")], rows))

    # ---------------------------------------------------------------- users
    @app.get("/users", response_class=HTMLResponse)
    async def users_page(request: Request, q: str = "", status: str = ""):
        await admin_tid(request)
        async with session_factory() as session:
            users = await users_svc.list_users(
                session, status=status or None, search=q or None, limit=100
            )
        rows = [{
            "id": u.id, "telegram_id": u.telegram_id,
            "username": u.username or "—", "name": u.first_name or "—",
            "language": u.language, "status": u.status,
            "joined": _fmt(u.created_at),
            "url": f"/users/{u.id}",
        } for u in users]
        return render(request, "table.html", **_table(
            "Users", [("telegram_id", "Telegram ID"), ("username", "Username"),
                      ("name", "Name"), ("language", "Lang"), ("status", "Status"),
                      ("joined", "Joined")], rows), search=q,
            export_url="/users/export",
            filter_chips=[
                ("All", "/users", status == ""),
                ("✅ Active", "/users?status=active", status == "active"),
                ("🚫 Suspended", "/users?status=suspended", status == "suspended"),
            ])

    @app.get("/users/{user_id}", response_class=HTMLResponse)
    async def user_detail(request: Request, user_id: int, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(404, "user not found")
            summary = await wallet_svc.wallet_summary(session, user.id)
            orders = await orders_svc.list_user_orders(session, user.id, limit=10)
            # Full history for the profile stats (A-Z: everything they did).
            all_orders = await orders_svc.list_user_orders(session, user.id, limit=200)
            txns = await wallet_svc.list_transactions(session, user.id, limit=10)
            deps = (await session.execute(
                select(DepositRequest).where(DepositRequest.user_id == user.id)
                .order_by(DepositRequest.id.desc()).limit(10))).scalars().all()
            wds = (await session.execute(
                select(WithdrawalRequest).where(WithdrawalRequest.user_id == user.id)
                .order_by(WithdrawalRequest.id.desc()).limit(10))).scalars().all()
            # Saved payout numbers (one-time wallet setup) — the admin
            # needs them to send withdrawal money.
            payout_rows = await payout_svc.list_accounts(session, user.id)
            payout_lines = []
            for row in payout_rows:
                m = await session.get(PaymentMethod, row.payment_method_id)
                payout_lines.append(
                    f"{m.name if m else '-'}: {row.account_number}"
                )
            # Smart batch 4 #42 — user 360: message history + free
            # account requests, so everything about this user is on
            # this one screen.
            msgs = (await session.execute(
                select(UserMessage).where(UserMessage.user_id == user.id)
                .order_by(UserMessage.id.desc()).limit(10))).scalars().all()
            fa_reqs = (await session.execute(
                select(FreeAccountRequest).where(FreeAccountRequest.user_id == user.id)
                .order_by(FreeAccountRequest.id.desc()).limit(10))).scalars().all()
            fa_rows = []
            for fa in fa_reqs:
                fa_product = await session.get(Product, fa.product_id) if fa.product_id else None
                fa_rows.append({
                    "id": f"FA-{fa.id}",
                    "country": fa_product.name if fa_product else "—",
                    "email": fa.email,
                    "status": fa.status,
                    "created": _fmt(fa.created_at),
                    "url": f"/free-accounts/{fa.id}",
                })
        done = sum(1 for o in all_orders if o.status in ("approved", "completed"))
        pending = sum(1 for o in all_orders if o.status in ("pending", "under_review"))
        buy_total = sum((o.total_amount for o in all_orders if o.kind == "buy"), Decimal("0"))
        sell_payout = sum((o.payout_amount or Decimal("0") for o in all_orders
                           if o.kind in ("sell", "quick_sell")), Decimal("0"))
        fields = [
            ("Telegram ID", user.telegram_id), ("Username", user.username or "—"),
            ("Name", user.first_name or "—"), ("Language", user.language),
            ("Status", user.status), ("Joined", _fmt(user.created_at)),
            ("Available", f"{summary['available_str']} BDT"),
            ("Pending", f"{summary['pending_str']} BDT"),
            ("Total orders", str(len(all_orders))),
            ("Approved", str(done)),
            ("Pending orders", str(pending)),
            ("Buy total", f"{money_str(buy_total)} BDT"),
            ("Sell payout total", f"{money_str(sell_payout)} BDT"),
            ("Payout numbers", "; ".join(payout_lines) or "—"),
            ("⭐ Rating", ("⭐" * (user.stars or 0) + f" ({user.stars}/5)") if user.stars else "—"),
            ("🎂 Birthday", user.birthday.strftime("%d %b %Y") if user.birthday else "—"),
        ]
        telegram_url = (
            f"https://t.me/{user.username}" if user.username
            else f"tg://user?id={user.telegram_id}"
        )
        actions = [("💬 Open in Telegram", telegram_url, False),
                   ("📩 Send ready message", f"/ready-messages?to={user.telegram_id}", False),
                   ("💬 View messages", f"/messages/{user.id}", False),
                   ("Suspend" if user.status == "active" else "Reactivate",
                    f"/users/{user.id}/{'suspend' if user.status == 'active' else 'reactivate'}", True)]
        if user.status == "active":
            # Smart batch 4 #48 — blacklist in one tap (suspends + audits).
            actions.append(("🚫 Blacklist", f"/users/{user.id}/blacklist", True))
        return render(request, "detail.html", title=f"User {user.telegram_id}",
                      fields=fields, actions=actions, error=error,
                      user_profile=user,
                      sub_tables=[
                          _table("Recent orders", [("order_number", "Order"), ("kind", "Kind"),
                                                   ("status", "Status"), ("total_amount", "Total BDT")],
                                 [{"order_number": o.order_number, "kind": o.kind,
                                   "status": o.status, "total_amount": f"{money_str(o.total_amount)} BDT",
                                   "url": f"/orders/{o.id}"} for o in orders]),
                          _table("Wallet transactions", [("transaction_id", "Transaction"), ("kind", "Kind"),
                                                         ("amount", "Amount BDT"), ("status", "Status"),
                                                         ("created", "Created")],
                                 [{"transaction_id": t.transaction_id, "kind": t.kind,
                                   "amount": f"{money_str(t.amount)} BDT", "status": t.status,
                                   "created": _fmt(t.created_at)} for t in txns]),
                          _table("Deposits", [("id", "ID"), ("amount", "Amount BDT"),
                                              ("reference", "Reference"), ("status", "Status"),
                                              ("created", "Created")],
                                 [{"id": d.id, "amount": money_str(d.amount),
                                   "reference": d.payment_reference or "—", "status": d.status,
                                   "created": _fmt(d.created_at), "url": f"/deposits/{d.id}"} for d in deps]),
                          _table("Withdrawals", [("id", "ID"), ("amount", "Amount BDT"),
                                                 ("account", "Account"), ("status", "Status"),
                                                 ("created", "Created")],
                                 [{"id": w.id, "amount": money_str(w.amount),
                                   "account": mask_account(w.account_number), "status": w.status,
                                   "created": _fmt(w.created_at), "url": f"/withdrawals/{w.id}"} for w in wds]),
                          _table("Messages", [("text", "Message"), ("direction", "Direction"),
                                            ("created", "Created")],
                                 [{"text": (m.text or "")[:80] or "—", "direction": m.direction,
                                   "created": _fmt(m.created_at),
                                   "url": f"/messages/{user.id}"} for m in msgs]),
                          _table("Free account requests", [("id", "ID"), ("country", "Country"),
                                                          ("email", "Email"), ("status", "Status"),
                                                          ("created", "Created")], fa_rows),
                      ])

    @app.post("/users/{user_id}/suspend")
    async def user_suspend(request: Request, user_id: int):
        tid = await require_perm(request, "users.suspend")
        try:
            async with session_factory() as session:
                await users_svc.suspend_user(session, user_id, reason=f"Suspended by admin {tid}")
        except (ValueError, AlreadyProcessedError) as exc:
            return await user_detail(request, user_id, error=str(exc))
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/reactivate")
    async def user_reactivate(request: Request, user_id: int):
        await require_perm(request, "users.suspend")
        try:
            async with session_factory() as session:
                await users_svc.reactivate_user(session, user_id)
        except (ValueError, AlreadyProcessedError) as exc:
            return await user_detail(request, user_id, error=str(exc))
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/stars")
    async def user_stars(request: Request, user_id: int, stars: str = Form("0")):
        """Smart batch 4 #47 — admin star rating, 0-5 (0 = not rated)."""
        await require_perm(request, "users.suspend")
        try:
            n = int((stars or "0").strip())
            if n < 0 or n > 5:
                raise ValueError("Stars must be 0-5.")
        except ValueError:
            return await user_detail(request, user_id, error="Stars must be 0-5.")
        async with session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(404, "user not found")
            user.stars = n
            await session.commit()
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/birthday")
    async def user_birthday(request: Request, user_id: int, birthday: str = Form("")):
        """Smart batch 4 #50 — set the user's birthday (YYYY-MM-DD).
        The scheduler DMs them a wish on the day."""
        await require_perm(request, "users.suspend")
        value = (birthday or "").strip()
        parsed = None
        if value:
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                return await user_detail(request, user_id, error="Birthday must be YYYY-MM-DD.")
        async with session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(404, "user not found")
            user.birthday = parsed
            await session.commit()
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    @app.post("/users/{user_id}/blacklist")
    async def user_blacklist(request: Request, user_id: int):
        """Smart batch 4 #48 — blacklist in one tap: suspends the user
        (same as Suspend = Ban) with an audit reason."""
        tid = await require_perm(request, "users.suspend")
        try:
            async with session_factory() as session:
                await users_svc.suspend_user(
                    session, user_id, reason=f"Blacklisted by admin {tid}")
        except (ValueError, AlreadyProcessedError) as exc:
            return await user_detail(request, user_id, error=str(exc))
        return RedirectResponse(f"/users/{user_id}", status_code=303)

    # ---------------------------------------------------------------- live inbox
    def _conversation_row(conv: dict) -> dict:
        last = conv["last_text"] or ""
        if len(last) > 80:
            last = last[:77] + "…"
        name = (conv["first_name"] or "").strip()
        handle = f"@{conv['username']}" if conv["username"] else str(conv["telegram_id"])
        return {
            "user": f"{handle} {name}".strip(),
            "last": last,
            "unread": conv["unread"],
            "time": _fmt(conv["last_created_at"]),
            "url": f"/messages/{conv['user_id']}",
            "view": "Open",
        }

    @app.get("/messages", response_class=HTMLResponse)
    async def messages_inbox(request: Request):
        """Live inbox: one row per user who messaged the bot. The page
        polls /messages.json every 5s, so new DMs appear live."""
        await admin_tid(request)
        async with session_factory() as session:
            convs = await messages_svc.list_conversations(session)
        return render(request, "messages.html", title="Messages · Live Inbox",
                      conversations=[_conversation_row(c) for c in convs])

    @app.get("/messages.json")
    async def messages_inbox_json(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            convs = await messages_svc.list_conversations(session)
        return {"conversations": [_conversation_row(c) for c in convs]}

    # NOTE: the .json route must be registered BEFORE /messages/{user_id} —
    # FastAPI returns 422 on the int route ("1.json" is not an int) instead
    # of falling through to the next route.
    @app.get("/messages/{user_id}.json")
    async def messages_detail_json(request: Request, user_id: int, after: int = 0):
        await admin_tid(request)
        async with session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(404, "user not found")
            msgs = await messages_svc.list_new_messages(session, user_id, after)
            # The admin is watching this chat live — new arrivals count as read.
            if msgs:
                await messages_svc.mark_read(session, user_id)
        return {"messages": [{
            "id": m.id, "direction": m.direction, "kind": m.kind,
            "text": m.text, "time": _fmt(m.created_at),
        } for m in msgs]}

    @app.get("/messages/{user_id}", response_class=HTMLResponse)
    async def messages_detail(request: Request, user_id: int):
        """Full chat history with one user. Opening it marks their
        messages read. The page polls for new messages every 3s."""
        await admin_tid(request)
        async with session_factory() as session:
            user = await session.get(User, user_id)
            if user is None:
                raise HTTPException(404, "user not found")
            msgs = await messages_svc.list_user_messages(session, user_id)
            await messages_svc.mark_read(session, user_id)
        return render(
            request, "messages_detail.html",
            title=f"Chat · @{user.username or user.telegram_id}",
            user=user,
            messages=[{
                "id": m.id, "direction": m.direction, "kind": m.kind,
                "text": m.text, "time": _fmt(m.created_at),
            } for m in msgs],
            last_id=msgs[-1].id if msgs else 0,
        )

    # ---------------------------------------------------------------- orders
    async def _resolve_order(session, identifier):
        """Resolve an order by numeric id or by order number (PP-...).

        The lists show order numbers, so an admin pasting a number into the
        URL (or following a stale link) must land on the order, not on a
        raw JSON 404.
        """
        identifier = str(identifier).strip()
        try:
            numeric_id = int(identifier)
        except (TypeError, ValueError):
            numeric_id = None
        if numeric_id is not None:
            order = await orders_svc.get_order(session, numeric_id)
            if order is not None:
                return order
        result = await session.execute(
            select(Order).where(Order.order_number == identifier))
        return result.scalars().first()

    async def _orders_list_response(request: Request, error: str, status_code: int = 200):
        """Render the /orders list with an error banner (used for a
        missing order instead of a raw JSON 404)."""
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, limit=100)
        return render(request, "table.html", **_table(
            "Orders", [("order_number", "Order"), ("kind", "Kind"), ("category", "Category"),
                       ("quantity", "Qty"), ("total", "Total BDT"), ("status", "Status"),
                       ("proof", "Proof"), ("created", "Created"), ("view", "View")],
            _order_rows(orders)), search="", error=error, status_code=status_code)

    def _order_rows(orders, list_url: str = "/orders", dup_refs: set | None = None):
        rows = []
        for o in orders:
            pending = o.status in ("pending", "under_review")
            number = o.order_number
            if dup_refs and o.payment_reference and o.payment_reference in dup_refs:
                number = f"{number} ⚠️ DUP"
            rows.append({
                "order_number": number, "kind": o.kind,
                "category": o.category or "—", "quantity": str(o.quantity),
                "total": money_str(o.total_amount), "status": _status_text(o.status),
                "proof": "📷 yes" if o.payment_proof_path else "—",
                "created": _fmt(o.created_at), "url": f"/orders/{o.id}",
                "view": "View",
                **_list_action_buttons(
                    f"/orders/{o.id}/approve" if pending else None,
                    f"/orders/{o.id}/reject" if pending else None,
                    list_url),
            })
        return rows

    @app.get("/orders", response_class=HTMLResponse)
    async def orders_page(request: Request, q: str = "", status: str = "", kind: str = "", waiting: str = ""):
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(
                session, query=q or None, status=status or None, kind=kind or None, limit=100
            )
            dup_refs = await _duplicate_refs(session)
        if waiting == "24h":
            cutoff = _waiting_24h_cutoff()
            orders = [o for o in orders
                      if o.status in ("pending", "under_review")
                      and _as_aware(o.created_at) and _as_aware(o.created_at) < cutoff]
        return render(request, "table.html", **_table(
            "Orders", [("order_number", "Order"), ("kind", "Kind"), ("category", "Category"),
                       ("quantity", "Qty"), ("total", "Total BDT"), ("status", "Status"),
                       ("proof", "Proof"), ("created", "Created"), ("view", "View"),
                       ("actions", "Actions")], _order_rows(orders, "/orders", dup_refs)), search=q,
            export_url="/orders/export",
            filter_chips=[
                ("All", "/orders", status == "" and waiting == ""),
                ("⏳ Pending", "/orders?status=pending", status == "pending" and waiting == ""),
                ("⏳ 24h+ waiting", "/orders?status=pending&waiting=24h", waiting == "24h"),
                ("✅ Approved", "/orders?status=approved", status == "approved"),
                ("✔️ Completed", "/orders?status=completed", status == "completed"),
                ("❌ Rejected", "/orders?status=rejected", status == "rejected"),
            ])

    @app.get("/orders/buy", response_class=HTMLResponse)
    async def buy_orders_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, kind="buy", limit=100)
        return render(request, "table.html", **_table(
            "Buy Orders", [("order_number", "Order"), ("quantity", "Qty"),
                           ("total", "Total BDT"), ("status", "Status"),
                           ("proof", "Proof"), ("created", "Created"), ("view", "View"),
                           ("actions", "Actions")],
            _order_rows(orders, "/orders/buy")))

    @app.get("/orders/sell", response_class=HTMLResponse)
    async def sell_orders_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, kind="sell", limit=100)
        return render(request, "table.html", **_table(
            "Sell Orders", [("order_number", "Order"), ("category", "Category"),
                            ("quantity", "Qty"), ("total", "Payout BDT"), ("status", "Status"),
                            ("proof", "Proof"), ("created", "Created"), ("view", "View"),
                            ("actions", "Actions")], _order_rows(orders, "/orders/sell")))

    @app.get("/orders/quick-sell", response_class=HTMLResponse)
    async def quick_sell_orders_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            orders = await orders_svc.search_orders(session, kind="quick_sell", limit=100)
        return render(request, "table.html", **_table(
            "Quick Sell Orders", [("order_number", "Order"), ("category", "Category"),
                                  ("quantity", "Qty"), ("total", "Payout BDT"), ("status", "Status"),
                                  ("proof", "Proof"), ("created", "Created"), ("view", "View"),
                                  ("actions", "Actions")], _order_rows(orders, "/orders/quick-sell")))

    @app.get("/orders/{order_id}", response_class=HTMLResponse)
    async def order_detail(request: Request, order_id: str, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            order = await _resolve_order(session, order_id)
            if order is None:
                return await _orders_list_response(
                    request, error=f"Order not found: {order_id}", status_code=404)
            user = await session.get(User, order.user_id)
            product = await session.get(Product, order.product_id) if order.product_id else None
            method = await session.get(PaymentMethod, order.payment_method_id) if order.payment_method_id else None
            history = (await session.execute(
                select(OrderStatusHistory)
                .where(OrderStatusHistory.order_id == order.id)
                .order_by(OrderStatusHistory.id.desc())
            )).scalars().all()
            # The same user's other orders (A-Z: what else they bought/sold).
            others = [o for o in await orders_svc.list_user_orders(session, user.id, limit=11)
                      if o.id != order.id][:10]
            dup_refs = await _duplicate_refs(session)
        # Simple labels (owner order 2 Dec 2026): a non-technical admin
        # must see everything at a glance — user name, GPA Order ID for
        # coupon cashback (not a generic "ref"), plain status, waiting time.
        is_coupon = order.kind in ("sell", "quick_sell") and order.category == "coupon"
        fields = [
            ("Order", order.order_number),
            ("User", _user_label(user)),
            ("Telegram ID", user.telegram_id),
            ("Product", product.name if product else "—"),
            ("Kind", order.kind), ("Category", order.category or "—"),
            ("Payment method", method.name if method else "—"),
            ("Quantity", str(order.quantity)),
            ("Unit price", f"{money_str(order.unit_price)} BDT" if order.unit_price is not None else "—"),
            ("Total", f"{money_str(order.total_amount)} BDT"),
            ("Payout", f"{money_str(order.payout_amount)} BDT" if order.payout_amount is not None else "—"),
            ("Status", _status_text(order.status)),
            ("🔢 GPA Order ID" if is_coupon else "Payment ref", order.payment_reference or "—"),
            ("⚠️ Duplicate TrxID?",
             "Yes — already used on another record, check before approving."
             if order.payment_reference in dup_refs else "No — not used before"),
            ("📷 Order screenshot" if is_coupon else "Payment proof",
             "📷 attached — see below" if order.payment_proof_path else "—"),
            ("Admin note", order.admin_note or "—"),
            ("Created", _fmt(order.created_at)),
        ]
        if order.status in ("pending", "under_review"):
            fields.append(("⏳ Waiting", _waiting_str(order.created_at)))
        if order.buyer_email:
            # Guided buy (owner order 2 Dec 2026): the Google email the
            # account goes to — the admin needs it at a glance.
            fields.insert(3, ("📧 Buyer email", order.buyer_email))
        if order.buyer_password:
            # Urgent fix (owner order 3 Dec 2026, ~21:12): the password
            # the admin needs to log in — admin-only dashboard.
            fields.insert(4, ("🔑 Buyer password",
                              free_acct_svc.display_password(order.buyer_password)))
        actions = [("👤 User profile", f"/users/{user.id}", False),
                   ("📩 Send ready message", f"/ready-messages?to={user.telegram_id}", False)]
        if order.status in ("pending", "under_review"):
            actions += [("Approve", f"/orders/{order.id}/approve", True),
                        ("Reject", f"/orders/{order.id}/reject", True)]
        # One-tap order summary for posting (smart batch 1).
        summary = (
            f"Order {order.order_number}\n"
            f"Product: {product.name if product else order.category or '—'}\n"
            f"Qty: {order.quantity} • Total: {money_str(order.total_amount)} BDT"
            + (f" • Payout: {money_str(order.payout_amount)} BDT" if order.payout_amount is not None else "")
            + f"\nUser: @{user.username or user.telegram_id} ({user.telegram_id})\n"
            f"Status: {order.status}"
        )
        return render(request, "detail.html", title=f"Order {order.order_number}",
                      fields=fields, actions=actions, error=error,
                      copy_text=summary,
                      note_form={"action": f"/orders/{order.id}/note", "value": order.admin_note or ""},
                      proof_image=f"/proofs/{order.payment_proof_path}" if order.payment_proof_path else None,
                      proof_title="Order screenshot · Budget & history screenshot" if is_coupon else None,
                      sub_tables=[
                          _table("Status history", [("new_status", "Status"), ("note", "Note"),
                                                    ("created", "When")],
                                 [{"new_status": h.new_status, "note": h.note or "—",
                                   "created": _fmt(h.created_at)} for h in history]),
                          _table(f"Other orders by this user · @{user.username or user.telegram_id}",
                                 [("order_number", "Order"), ("kind", "Kind"),
                                  ("status", "Status"), ("total_amount", "Total BDT")],
                                 [{"order_number": o.order_number, "kind": o.kind,
                                   "status": o.status, "total_amount": f"{money_str(o.total_amount)} BDT",
                                   "url": f"/orders/{o.id}"} for o in others]),
                      ])

    @app.post("/orders/{order_id}/approve")
    async def order_approve(request: Request, order_id: str, next: str = Form("")):
        tid = await require_perm(request, "orders.approve")
        back = _safe_next(next)
        async with session_factory() as session:
            order = await _resolve_order(session, order_id)
            if order is None:
                if back:
                    return RedirectResponse(
                        _with_param(back, "error", f"Order not found: {order_id}"), status_code=303)
                return await _orders_list_response(
                    request, error=f"Order not found: {order_id}", status_code=404)
            order_id_int = order.id
            order_number = order.order_number
        try:
            async with session_factory() as session:
                order = await orders_svc.set_order_status(session, order_id_int, "approved", tid, note="Approved via web dashboard")
                await admin_svc.audit(session, tid, "order.approve", f"order={order.order_number}")
                method = await session.get(PaymentMethod, order.payment_method_id) if order.payment_method_id else None
                method_name = method.name if method else None
                user = await session.get(User, order.user_id)
                product = await session.get(Product, order.product_id) if order.product_id else None
                buyer_name = (user.first_name or user.username) if user else None
                buyer_tid = user.telegram_id if user else None
                product_name = product.name if product else order.category
                quantity = order.quantity
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await order_detail(request, order_id, error=str(exc))
        await _notify_user(order.user_id, f"✅ Your order {order_number} was approved!")
        await group_posts_svc.post_payment_success(
            bot, kind="order", ref=order_number,
            amount=order.total_amount, method_name=method_name,
            reference=order.payment_reference,
            proof_path=order.payment_proof_path,
            buyer_name=buyer_name, buyer_telegram_id=buyer_tid,
            product_name=product_name, quantity=quantity,
        )
        if back:
            return RedirectResponse(
                _with_param(back, "msg", f"Order {order_number} approved"), status_code=303)
        return RedirectResponse(
            _with_param(f"/orders/{order_id_int}", "msg", f"Order {order_number} approved"),
            status_code=303)

    @app.post("/orders/{order_id}/reject")
    async def order_reject(request: Request, order_id: str, next: str = Form("")):
        tid = await require_perm(request, "orders.approve")
        back = _safe_next(next)
        async with session_factory() as session:
            order = await _resolve_order(session, order_id)
            if order is None:
                if back:
                    return RedirectResponse(
                        _with_param(back, "error", f"Order not found: {order_id}"), status_code=303)
                return await _orders_list_response(
                    request, error=f"Order not found: {order_id}", status_code=404)
            order_id_int = order.id
            order_number = order.order_number
        try:
            async with session_factory() as session:
                order = await orders_svc.set_order_status(session, order_id_int, "rejected", tid, note="Rejected via web dashboard")
                await admin_svc.audit(session, tid, "order.reject", f"order={order.order_number}")
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await order_detail(request, order_id, error=str(exc))
        await _notify_user(
            order.user_id,
            f"❌ Your order {order_number} was rejected. Contact support for details.")
        if back:
            return RedirectResponse(
                _with_param(back, "msg", f"Order {order_number} rejected"), status_code=303)
        return RedirectResponse(
            _with_param(f"/orders/{order_id_int}", "msg", f"Order {order_number} rejected"),
            status_code=303)

    @app.post("/orders/{order_id}/note")
    async def order_note(request: Request, order_id: str, note: str = Form("")):
        """Admin note on an order (smart batch 1) — a private reminder
        for the admin, shown on the order detail page."""
        tid = await require_perm(request, "orders.approve")
        async with session_factory() as session:
            order = await _resolve_order(session, order_id)
            if order is None:
                return RedirectResponse(_with_param("/orders", "error", f"Order not found: {order_id}"), status_code=303)
            order.admin_note = note.strip() or None
            await session.commit()
            await admin_svc.audit(session, tid, "order.note", f"order={order.order_number}")
        return RedirectResponse(_with_param(f"/orders/{order.id}", "msg", "Note saved"), status_code=303)

    # ---------------------------------------------------------------- wallet
    @app.get("/wallet", response_class=HTMLResponse)
    async def wallet_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            wallets = (await session.execute(select(Wallet).order_by(Wallet.id.desc()).limit(100))).scalars().all()
            rows = []
            for w in wallets:
                user = await session.get(User, w.user_id)
                rows.append({
                    "user": f"@{user.username or user.telegram_id}",
                    "available": money_str(w.available_balance),
                    "pending": money_str(w.pending_balance),
                    "url": f"/users/{w.user_id}",
                })
        return render(request, "table.html", **_table(
            "Wallets", [("user", "User"), ("available", "Available BDT"), ("pending", "Pending BDT")], rows))

    # ---------------------------------------------------------------- deposits / withdrawals
    @app.get("/deposits", response_class=HTMLResponse)
    async def deposits_page(request: Request, status: str = "", waiting: str = ""):
        await admin_tid(request)
        async with session_factory() as session:
            stmt = select(DepositRequest).order_by(DepositRequest.id.desc()).limit(100)
            if status:
                stmt = stmt.where(DepositRequest.status == status)
            rows_db = (await session.execute(stmt)).scalars().all()
            if waiting == "24h":
                cutoff = _waiting_24h_cutoff()
                rows_db = [r for r in rows_db
                           if r.status == "pending" and _as_aware(r.created_at) and _as_aware(r.created_at) < cutoff]
            dup_refs = await _duplicate_refs(session)
            rows = []
            for r in rows_db:
                r_user = await session.get(User, r.user_id)
                rows.append({
                    "id": r.id, "user": f"@{r_user.username or r_user.telegram_id}" if r_user else "—",
                    "amount": money_str(r.amount),
                    "reference": (f"{r.payment_reference} ⚠️ DUP"
                                  if r.payment_reference in dup_refs else r.payment_reference or "—"),
                    "status": _status_text(r.status),
                    "proof": "📷 yes" if r.payment_proof_path else "—",
                    "created": _fmt(r.created_at), "url": f"/deposits/{r.id}",
                    **_list_action_buttons(
                        f"/deposits/{r.id}/approve" if r.status == "pending" else None,
                        f"/deposits/{r.id}/reject" if r.status == "pending" else None,
                        "/deposits"),
                })
        return render(request, "table.html", **_table(
            "Deposit Requests", [("id", "ID"), ("user", "User"), ("amount", "Amount BDT"),
                                 ("reference", "TrxID"), ("status", "Status"),
                                 ("proof", "Proof"), ("created", "Created"),
                                 ("actions", "Actions")], rows),
            export_url="/deposits/export",
            filter_chips=[
                ("All", "/deposits", status == "" and waiting == ""),
                ("⏳ Pending", "/deposits?status=pending", status == "pending" and waiting == ""),
                ("⏳ 24h+ waiting", "/deposits?status=pending&waiting=24h", waiting == "24h"),
                ("✅ Approved", "/deposits?status=approved", status == "approved"),
                ("❌ Rejected", "/deposits?status=rejected", status == "rejected"),
            ])

    @app.get("/deposits/{dep_id}", response_class=HTMLResponse)
    async def deposit_detail(request: Request, dep_id: int, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            dep = await session.get(DepositRequest, dep_id)
            if dep is None:
                raise HTTPException(404, "not found")
            method = await session.get(PaymentMethod, dep.payment_method_id)
            user = await session.get(User, dep.user_id)
            dup_refs = await _duplicate_refs(session)
        fields = [("User", _user_label(user)),
                  ("Telegram ID", user.telegram_id if user else "—"),
                  ("Method", method.name if method else "—"),
                  ("Amount", f"{money_str(dep.amount)} BDT"),
                  ("🔢 TrxID", dep.payment_reference or "—"),
                  ("⚠️ Duplicate TrxID?",
                   "Yes — already used on another record, check before approving."
                   if dep.payment_reference in dup_refs else "No — not used before"),
                  ("Payment proof", "📷 attached — see below" if dep.payment_proof_path else "—"),
                  ("Status", _status_text(dep.status)), ("Created", _fmt(dep.created_at))]
        if dep.status == "pending":
            fields.append(("⏳ Waiting", _waiting_str(dep.created_at)))
        actions = [("👤 User profile", f"/users/{dep.user_id}", False),
                   ("📩 Send ready message", f"/ready-messages?to={user.telegram_id}", False)] if user else []
        actions += [("Approve", f"/deposits/{dep.id}/approve", True),
                    ("Reject", f"/deposits/{dep.id}/reject", True)] if dep.status == "pending" else []
        return render(request, "detail.html", title=f"Deposit #{dep.id}", fields=fields, actions=actions,
                      error=error,
                      proof_image=f"/proofs/{dep.payment_proof_path}" if dep.payment_proof_path else None)

    @app.post("/deposits/{dep_id}/approve")
    async def deposit_approve(request: Request, dep_id: int, next: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                dep, _entry = await wallet_svc.approve_deposit(session, dep_id, tid)
                method = await session.get(PaymentMethod, dep.payment_method_id)
                method_name = method.name if method else None
                user = await session.get(User, dep.user_id)
                buyer_name = (user.first_name or user.username) if user else None
                buyer_tid = user.telegram_id if user else None
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await deposit_detail(request, dep_id, error=str(exc))
        await _notify_user(
            dep.user_id,
            f"✅ Your deposit of {money_str(dep.amount)} BDT was approved and credited!")
        await group_posts_svc.post_payment_success(
            bot, kind="deposit", ref=f"#{dep_id}",
            amount=dep.amount, method_name=method_name,
            reference=dep.payment_reference,
            proof_path=dep.payment_proof_path,
            buyer_name=buyer_name, buyer_telegram_id=buyer_tid,
        )
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Deposit #{dep_id} approved"), status_code=303)
        return RedirectResponse(
            _with_param(f"/deposits/{dep_id}", "msg", f"Deposit #{dep_id} approved"),
            status_code=303)

    @app.post("/deposits/{dep_id}/reject")
    async def deposit_reject(request: Request, dep_id: int, next: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                dep = await wallet_svc.reject_deposit(session, dep_id, tid)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await deposit_detail(request, dep_id, error=str(exc))
        await _notify_user(dep.user_id, "❌ Your deposit request was rejected.")
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Deposit #{dep_id} rejected"), status_code=303)
        return RedirectResponse(
            _with_param(f"/deposits/{dep_id}", "msg", f"Deposit #{dep_id} rejected"),
            status_code=303)

    @app.get("/withdrawals", response_class=HTMLResponse)
    async def withdrawals_page(request: Request, status: str = "", waiting: str = ""):
        await admin_tid(request)
        async with session_factory() as session:
            stmt = select(WithdrawalRequest).order_by(WithdrawalRequest.id.desc()).limit(100)
            if status:
                stmt = stmt.where(WithdrawalRequest.status == status)
            rows_db = (await session.execute(stmt)).scalars().all()
            if waiting == "24h":
                cutoff = _waiting_24h_cutoff()
                rows_db = [r for r in rows_db
                           if r.status == "pending" and _as_aware(r.created_at) and _as_aware(r.created_at) < cutoff]
            rows = []
            for r in rows_db:
                r_user = await session.get(User, r.user_id)
                rows.append({
                    "id": r.id, "user": f"@{r_user.username or r_user.telegram_id}" if r_user else "—",
                    "amount": money_str(r.amount),
                    "account": mask_account(r.account_number), "status": _status_text(r.status),
                    "created": _fmt(r.created_at), "url": f"/withdrawals/{r.id}",
                    **_list_action_buttons(
                        f"/withdrawals/{r.id}/approve" if r.status == "pending" else None,
                        f"/withdrawals/{r.id}/reject" if r.status == "pending" else None,
                        "/withdrawals"),
                })
        return render(request, "table.html", **_table(
            "Withdrawal Requests", [("id", "ID"), ("user", "User"), ("amount", "Amount BDT"),
                                    ("account", "Account"), ("status", "Status"), ("created", "Created"),
                                    ("actions", "Actions")], rows),
            export_url="/withdrawals/export",
            filter_chips=[
                ("All", "/withdrawals", status == "" and waiting == ""),
                ("⏳ Pending", "/withdrawals?status=pending", status == "pending" and waiting == ""),
                ("⏳ 24h+ waiting", "/withdrawals?status=pending&waiting=24h", waiting == "24h"),
                ("✅ Approved", "/withdrawals?status=approved", status == "approved"),
                ("❌ Rejected", "/withdrawals?status=rejected", status == "rejected"),
            ])

    @app.get("/payout-queue", response_class=HTMLResponse)
    async def payout_queue(request: Request):
        """Payout queue (smart batch 2 #21 + #24): every pending
        withdrawal on ONE screen — full account numbers (the admin
        needs them to send the money), oldest first, with a Copy-all
        button for tonight's payout list. Approve only AFTER sending
        the money by hand — the bot never sends money itself."""
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = (await session.execute(
                select(WithdrawalRequest).where(WithdrawalRequest.status == "pending")
                .order_by(WithdrawalRequest.id.asc())
            )).scalars().all()
            rows = []
            lines = []
            for r in rows_db:
                user = await session.get(User, r.user_id)
                method = await session.get(PaymentMethod, r.payment_method_id)
                name = f"@{user.username or user.telegram_id}" if user else f"#{r.user_id}"
                rows.append({
                    "user": name, "amount": money_str(r.amount),
                    "method": method.name if method else "—",
                    "account": r.account_number or "—",
                    "waiting": _waiting_str(r.created_at),
                    "url": f"/withdrawals/{r.id}",
                    **_list_action_buttons(
                        f"/withdrawals/{r.id}/approve",
                        f"/withdrawals/{r.id}/reject",
                        "/payout-queue"),
                })
                lines.append(
                    f"{name} • {money_str(r.amount)} BDT • "
                    f"{method.name if method else '—'} • {r.account_number or '—'}")
        return render(request, "table.html", **_table(
            "Payout Queue — tonight's payouts", [
                ("user", "User"), ("amount", "Amount BDT"), ("method", "Method"),
                ("account", "Account (full)"), ("waiting", "⏳ Waiting"),
                ("actions", "Actions")], rows),
            copy_text="\n".join(lines) if lines else None,
            export_url="/withdrawals/export")

    @app.get("/withdrawals/{wd_id}", response_class=HTMLResponse)
    async def withdrawal_detail(request: Request, wd_id: int, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            wd = await session.get(WithdrawalRequest, wd_id)
            if wd is None:
                raise HTTPException(404, "not found")
            method = await session.get(PaymentMethod, wd.payment_method_id)
            user = await session.get(User, wd.user_id)
        # Full details (owner order 1 Dec 2026): the admin needs the FULL
        # account number to send the money — the list page masks it, but
        # the detail page shows it in full (admin-only page, same as the
        # free-account password). Plus the user + profile link.
        fields = [("ID", wd.id),
                  ("User", _user_label(user)),
                  ("Telegram ID", user.telegram_id if user else "—"),
                  ("Method", method.name if method else "—"),
                  ("Amount", f"{money_str(wd.amount)} BDT"),
                  ("Account", wd.account_number or "—"),
                  ("Status", _status_text(wd.status)), ("Created", _fmt(wd.created_at))]
        if wd.status == "pending":
            fields.append(("⏳ Waiting", _waiting_str(wd.created_at)))
        if wd.reviewed_by:
            fields += [("Reviewed by", str(wd.reviewed_by)),
                       ("Reviewed at", _fmt(wd.reviewed_at))]
        if wd.status == "rejected" and wd.review_note:
            # Rejection reason (owner order 2 Dec 2026): the admin types
            # it when rejecting (dashboard form or bot), so a rejected
            # withdrawal is never a mystery.
            fields.append(("Rejection reason", wd.review_note))
        actions = [("👤 User profile", f"/users/{wd.user_id}", False),
                   ("📩 Send ready message", f"/ready-messages?to={user.telegram_id}", False)]
        reject_form = None
        if wd.status == "pending":
            # Approve stays a 1-tap button; Reject lives in its own form
            # below so the admin can add the reason with it.
            actions += [("Approve", f"/withdrawals/{wd.id}/approve", True)]
            reject_form = {"action": f"/withdrawals/{wd.id}/reject"}
        return render(request, "detail.html", title=f"Withdrawal #{wd.id}", fields=fields, actions=actions,
                      reject_form=reject_form, error=error)

    @app.post("/withdrawals/{wd_id}/approve")
    async def withdrawal_approve(request: Request, wd_id: int, next: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                wd, _entry = await wallet_svc.approve_withdrawal(session, wd_id, tid)
                method = await session.get(PaymentMethod, wd.payment_method_id)
                method_name = method.name if method else None
                user = await session.get(User, wd.user_id)
                buyer_name = (user.first_name or user.username) if user else None
                buyer_tid = user.telegram_id if user else None
                user_lang = user.language if user else "en"
                # Low-balance alert (smart batch 2 #25): the withdrawal
                # just took money out — warn the user under 100 BDT.
                summary = await wallet_svc.wallet_summary(session, wd.user_id)
                low_balance = summary["available"] < Decimal("100")
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await withdrawal_detail(request, wd_id, error=str(exc))
        await _notify_user(
            wd.user_id, f"✅ Your withdrawal of {money_str(wd.amount)} BDT was approved!")
        if low_balance:
            await _notify_user(wd.user_id, t("low_balance", user_lang))
        await group_posts_svc.post_payment_success(
            bot, kind="withdrawal", ref=f"#{wd_id}",
            amount=wd.amount, method_name=method_name,
            account_number=wd.account_number,
            buyer_name=buyer_name, buyer_telegram_id=buyer_tid,
        )
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Withdrawal #{wd_id} approved"), status_code=303)
        return RedirectResponse(
            _with_param(f"/withdrawals/{wd_id}", "msg", f"Withdrawal #{wd_id} approved"),
            status_code=303)

    @app.post("/withdrawals/{wd_id}/reject")
    async def withdrawal_reject(request: Request, wd_id: int, next: str = Form(""),
                                reason: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                wd = await wallet_svc.reject_withdrawal(session, wd_id, tid, note=reason.strip())
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await withdrawal_detail(request, wd_id, error=str(exc))
        dm = "❌ Your withdrawal request was rejected."
        if reason.strip():
            dm += f" Reason: {reason.strip()}"
        await _notify_user(wd.user_id, dm)
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Withdrawal #{wd_id} rejected"), status_code=303)
        return RedirectResponse(
            _with_param(f"/withdrawals/{wd_id}", "msg", f"Withdrawal #{wd_id} rejected"),
            status_code=303)

    # ---------------------------------------------------------------- free accounts
    @app.get("/free-accounts", response_class=HTMLResponse)
    async def free_accounts_page(request: Request, status: str = "", waiting: str = ""):
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = await free_acct_svc.list_requests(session, status=status or None, limit=100)
            if waiting == "24h":
                cutoff = _waiting_24h_cutoff()
                rows_db = [r for r in rows_db
                           if r.status == "pending" and _as_aware(r.created_at) and _as_aware(r.created_at) < cutoff]
            # Oldest first for the pending queue (FIFO — nobody waits
            # longer than they have to); history views stay newest first.
            if status == "pending" or waiting == "24h":
                rows_db = sorted(rows_db, key=lambda r: _as_aware(r.created_at) or datetime.min.replace(tzinfo=timezone.utc))
            rows = []
            for r in rows_db:
                user = await session.get(User, r.user_id)
                product = await session.get(Product, r.product_id) if r.product_id else None
                rows.append({
                    "id": f"FA-{r.id}", "user": f"@{user.username or user.telegram_id}",
                    "country": product.name if product else "—",
                    "email": r.email, "status": _status_text(r.status),
                    "password": f"❌ WRONG ×{r.password_attempts}" if r.password_incorrect else "—",
                    "waiting": _waiting_str(r.created_at) if r.status == "pending" else "—",
                    "created": _fmt(r.created_at), "url": f"/free-accounts/{r.id}",
                    **_list_action_buttons(
                        f"/free-accounts/{r.id}/approve" if r.status == "pending" and r.logged_out else None,
                        f"/free-accounts/{r.id}/reject" if r.status == "pending" else None,
                        "/free-accounts"),
                })
        return render(request, "table.html", **_table(
            "Free Play Points Accounts", [("id", "ID"), ("user", "User"), ("country", "Country"),
                                         ("email", "Email"), ("status", "Status"),
                                         ("password", "Password"),
                                         ("waiting", "⏳ Waiting"),
                                         ("created", "Created"), ("actions", "Actions")], rows),
            export_url="/free-accounts/export",
            filter_chips=[
                ("All", "/free-accounts", status == "" and waiting == ""),
                ("⏳ Pending", "/free-accounts?status=pending", status == "pending" and waiting == ""),
                ("⏳ 24h+ waiting", "/free-accounts?status=pending&waiting=24h", waiting == "24h"),
                ("✅ Approved", "/free-accounts?status=approved", status == "approved"),
                ("❌ Rejected", "/free-accounts?status=rejected", status == "rejected"),
            ])

    @app.get("/free-accounts/{req_id}", response_class=HTMLResponse)
    async def free_account_detail(request: Request, req_id: int, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            req = await free_acct_svc.get_request(session, req_id)
            if req is None:
                raise HTTPException(404, "not found")
            user = await session.get(User, req.user_id)
            product = await session.get(Product, req.product_id) if req.product_id else None
            ready_messages = [
                {"id": m.id, "category": m.category, "title": m.title}
                for m in await ready_svc.list_active(session)
            ]
        # The password is shown in full BY DESIGN — the owner copies it to
        # his own phone, logs in once, and enables Play Points. Only admins
        # can open this page; never share the password with anyone else.
        code_display = "—"
        if req.code_requested_at is not None:
            code_display = (
                f"{free_acct_svc.CODE_TYPES.get(req.code_type or 'otp', req.code_type or '')}"
                f" → {req.code_value or '⏳ waiting…'}"
            )
        password_display = free_acct_svc.display_password(req.password)
        if req.password_incorrect:
            password_display += f" ❌ WRONG (attempts: {req.password_attempts})"
        # Play Points Perks (owner order 4 Dec 2026): the optional
        # 20 BDT one-time add-on — status + TrxID on one line; the
        # payment screenshot shows below via proof_image.
        if req.perks_enabled:
            if req.perks_status == "approved":
                perks_state = "✅ যাচাই হয়েছে"
            elif req.perks_status == "rejected":
                perks_state = "❌ বাতিল"
            else:
                perks_state = "⏳ যাচাই বাকি"
            perks_display = (
                f"✅ ON — {money_str(req.perks_fee_bdt)} BDT "
                f"(TrxID: {req.perks_reference or '—'}, {perks_state})"
            )
        else:
            perks_display = "❌ OFF — Free"
        fields = [("ID", f"FA-{req.id}"), ("User", _user_label(user)),
                  ("Telegram ID", user.telegram_id),
                  ("Country", product.name if product else "—"),
                  ("Email", req.email), ("Password", password_display),
                  ("🎁 Perks", perks_display),
                  ("Code", code_display),
                  ("Logged out", "✅ Yes" if req.logged_out else "❌ Not yet"),
                  ("Status", _status_text(req.status)), ("Created", _fmt(req.created_at))]
        if req.status == "rejected" and req.review_note:
            fields.append(("Rejection reason", req.review_note))
        if req.status == "pending":
            fields.append(("⏳ Waiting", _waiting_str(req.created_at)))
        actions = [("👤 User profile", f"/users/{user.id}", False)]
        reject_form = None
        if req.status == "pending":
            # Approve stays a 1-tap button; Reject lives in its own form
            # below so the admin can add the reason with it.
            # Audit fix (4 Dec 2026): Approve was shown before logout
            # even though the page says it only opens after logout —
            # tapping it just errored. Hide it until logged_out.
            if req.logged_out:
                actions += [("Approve", f"/free-accounts/{req.id}/approve", True)]
            reject_form = {"action": f"/free-accounts/{req.id}/reject"}
        steps = [
            ("1 · Request received", "done"),
            ("2 · Code" + (" — received ✅" if req.code_received_at
                           else " — requested…" if req.code_requested_at
                           else " (only if Google asks)"),
             "done" if req.code_received_at else "current" if req.code_requested_at else "todo"),
            ("3 · Logged out on your phone",
             "done" if req.logged_out else "current"),
            ("4 · Approved",
             "done" if req.status == "approved" else "current" if req.logged_out else "todo"),
        ]
        free_account = {
            "req_id": req.id, "steps": steps,
            "code_type": req.code_type or "otp", "code_note": req.code_note or "",
            "code_value": req.code_value, "logged_out": req.logged_out,
            "password_incorrect": req.password_incorrect,
            "password_attempts": req.password_attempts,
            "ready_messages": ready_messages,
            "perks_enabled": bool(req.perks_enabled),
            "perks_status": req.perks_status or "none",
        }
        return render(request, "detail.html", title=f"Free Account FA-{req.id}",
                      fields=fields, actions=actions, error=error,
                      proof_image=f"/proofs/{req.perks_proof_path}" if req.perks_proof_path else None,
                      proof_title="Perks payment screenshot · Perks পেমেন্টের স্ক্রিনশট",
                      reject_form=reject_form,
                      free_account=free_account if req.status == "pending" else None)

    @app.post("/free-accounts/{req_id}/approve")
    async def free_account_approve(request: Request, req_id: int, next: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await free_acct_svc.approve_request(session, req_id, tid)
                user = await session.get(User, req.user_id)
                product = await session.get(Product, req.product_id) if req.product_id else None
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await free_account_detail(request, req_id, error=str(exc))
        await _notify_user(
            req.user_id, "🎉 Your free Play Points account is ready! "
            "The admin enabled Play Points"
            + (" and Perks" if req.perks_enabled else "")
            + " on your account.")
        await group_posts_svc.post_free_account_approved(
            bot, req_id=req.id,
            country_name=product.name if product else "Play Points",
            buyer_name=(user.first_name or user.username) if user else None,
            buyer_telegram_id=user.telegram_id if user else None,
            perks_fee_bdt=req.perks_fee_bdt if req.perks_enabled else None,
        )
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Free account FA-{req_id} approved"), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", f"Free account FA-{req_id} approved"),
            status_code=303)

    @app.post("/free-accounts/{req_id}/request-code")
    async def free_account_request_code(
        request: Request, req_id: int,
        code_type: str = Form("otp"), note: str = Form(""), next: str = Form(""),
    ):
        """Admin asks for WHATEVER code Google wants (otp / approve /
        backup / other + a note). The bot asks the user, who taps 'Send
        code' and types it; the code lands in the admin DM + detail page."""
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await free_acct_svc.request_code(session, req_id, tid, code_type, note)
                user = await session.get(User, req.user_id)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await free_account_detail(request, req_id, error=str(exc))
        if bot is not None and user is not None:
            await ask_user_for_code(bot, user, req)
        label = free_acct_svc.CODE_TYPES.get(req.code_type or "otp", req.code_type or "")
        msg = f"Code requested for FA-{req_id} ({label}) — the user was asked to send it"
        if back:
            return RedirectResponse(_with_param(back, "msg", msg), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", msg), status_code=303)

    @app.post("/free-accounts/{req_id}/logged-out")
    async def free_account_logged_out(request: Request, req_id: int, next: str = Form("")):
        """Admin confirms he logged out of the account on his phone after
        enabling Play Points. Unlocks the Approve button."""
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                await free_acct_svc.mark_logged_out(session, req_id, tid)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await free_account_detail(request, req_id, error=str(exc))
        msg = f"FA-{req_id} marked logged out — you can approve now"
        if back:
            return RedirectResponse(_with_param(back, "msg", msg), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", msg), status_code=303)

    @app.post("/free-accounts/{req_id}/password-incorrect")
    async def free_account_password_incorrect(request: Request, req_id: int, next: str = Form("")):
        """The password does not log in. Mark it and the bot auto-asks
        the user to reset (Forgot password) and send the NEW password.
        One wrong password costs the user nothing."""
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await free_acct_svc.mark_password_incorrect(session, req_id, tid)
                user = await session.get(User, req.user_id)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await free_account_detail(request, req_id, error=str(exc))
        if bot is not None and user is not None:
            await ask_user_for_new_password(bot, user, req)
        msg = f"FA-{req_id} password marked incorrect — the user was asked for a new password"
        if back:
            return RedirectResponse(_with_param(back, "msg", msg), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", msg), status_code=303)

    @app.post("/free-accounts/{req_id}/send-message")
    async def free_account_send_message(
        request: Request, req_id: int,
        template_id: int = Form(...), next: str = Form(""),
    ):
        """Send one ready message to this request's user, in their language."""
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        async with session_factory() as session:
            req = await free_acct_svc.get_request(session, req_id)
            template = await ready_svc.get_message(session, template_id)
            user = await session.get(User, req.user_id) if req is not None else None
        if req is None or template is None or user is None:
            return RedirectResponse(
                _with_param(f"/free-accounts/{req_id}", "error", "request, template or user not found"),
                status_code=303)
        await _notify_user(user.id, ready_svc.text_for(user.language, template))
        msg = f"Sent '{template.title}' to FA-{req_id} user"
        if back:
            return RedirectResponse(_with_param(back, "msg", msg), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", msg), status_code=303)

    @app.post("/free-accounts/{req_id}/reject")
    async def free_account_reject(request: Request, req_id: int, next: str = Form(""),
                                  reason: str = Form("")):
        tid = await require_perm(request, "finance.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await free_acct_svc.get_request(session, req_id)
                if req is None:
                    raise ValueError("request not found")
                if req.status != "pending":
                    raise AlreadyProcessedError(f"request already {req.status}")
                # A bad Perks payment means the whole request is rejected
                # — the reason is stored and told to the user, who may
                # retry the free request.
                req.review_note = (reason or "").strip() or None
                req = await free_acct_svc.reject_request(session, req_id, tid)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await free_account_detail(request, req_id, error=str(exc))
        dm = ("❌ Your free Play Points account request was rejected. "
              "You can try again with correct details.")
        if reason.strip():
            dm += f" Reason: {reason.strip()}"
        await _notify_user(req.user_id, dm)
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Free account FA-{req_id} rejected"), status_code=303)
        return RedirectResponse(
            _with_param(f"/free-accounts/{req_id}", "msg", f"Free account FA-{req_id} rejected"),
            status_code=303)

    # ---------------------------------------------------------------- payment methods / products / pricing
    @app.get("/payment-methods", response_class=HTMLResponse)
    async def payment_methods_page(request: Request, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            methods = await payments_svc.list_payment_methods(session, active_only=False)
        rows = [{
            "name": m.name, "account_name": m.account_name or "—",
            "account": mask_account(m.account_number),
            "active": "yes" if m.is_active else "no",
        } for m in methods]
        return render(request, "table.html", **_table(
            "Payment Methods", [("name", "Method"), ("account_name", "Account Name"),
                                ("account", "Account"), ("active", "Active")], rows),
            error=error,
            add_form="/payment-methods/add",
            add_fields=[("name", "Method name"), ("account_name", "Account name"),
                        ("account_number", "Account number"), ("instructions", "Instructions")])

    @app.post("/payment-methods/add")
    async def payment_method_add(
        request: Request, name: str = Form(...), account_name: str = Form(""),
        account_number: str = Form(""), instructions: str = Form(""),
    ):
        await require_perm(request, "payments.manage")
        try:
            async with session_factory() as session:
                await payments_svc.create_payment_method(
                    session, name, account_name or None, account_number or None,
                    instructions or None,
                )
        except (ValueError, AlreadyProcessedError) as exc:
            return await payment_methods_page(request, error=str(exc))
        return RedirectResponse("/payment-methods", status_code=303)

    @app.get("/products", response_class=HTMLResponse)
    async def products_page(request: Request, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            products = await products_svc.list_products(session, active_only=False)
        rows = []
        for p in products:
            price = await products_svc.get_active_price(session, p.id)
            rows.append({
                "name": p.name, "kind": p.kind,
                "buy_price": money_str(price.buy_price) if price and price.buy_price is not None else "not set",
                "sell_rate": money_str(price.sell_rate) if price and price.sell_rate is not None else "not set",
                "active": "yes" if p.is_active else "no",
                "edit_url": f"/pricing?product={p.id}",
            })
        return render(request, "table.html", **_table(
            "Products", [("name", "Product"), ("kind", "Kind"), ("buy_price", "Buy price BDT"),
                         ("sell_rate", "Sell rate BDT"), ("active", "Active"), ("edit", "Edit")], rows),
            error=error,
            add_form="/products/add",
            add_fields=[("name", "Product name"), ("kind", "Kind (buy / play_credit / gpc)"),
                        ("buy_price", "Buy price BDT (optional)"),
                        ("sell_rate", "Sell rate BDT (optional)"),
                        ("min_qty", "Min qty (default 1)"),
                        ("max_qty", "Max qty (default 1000)")])

    @app.post("/products/add")
    async def product_add(
        request: Request, name: str = Form(...), kind: str = Form(...),
        buy_price: str = Form(""), sell_rate: str = Form(""),
        min_qty: str = Form("1"), max_qty: str = Form("1000"),
    ):
        # Same single-step flow as the Telegram /admin product add: name,
        # kind, buy price and sell rate together (prices used to need a
        # second step on the Pricing page).
        await require_perm(request, "products.manage")
        try:
            # Validate the prices BEFORE creating the product, so a bad
            # number leaves nothing behind.
            from app.utils import to_decimal  # noqa: PLC0415
            if buy_price.strip():
                to_decimal(buy_price.strip())
            if sell_rate.strip():
                to_decimal(sell_rate.strip())
            to_decimal(min_qty.strip() or "1")
            to_decimal(max_qty.strip() or "1000")
            async with session_factory() as session:
                product = await products_svc.create_product(session, name.strip(), kind.strip())
                if buy_price.strip() or sell_rate.strip():
                    await products_svc.set_price(
                        session, product.id,
                        buy_price=buy_price.strip() or None,
                        sell_rate=sell_rate.strip() or None,
                        min_qty=min_qty.strip() or "1",
                        max_qty=max_qty.strip() or "1000",
                    )
        except (ValueError, AlreadyProcessedError) as exc:
            return await products_page(request, error=str(exc))
        return RedirectResponse("/products", status_code=303)

    @app.get("/pricing", response_class=HTMLResponse)
    async def pricing_page(request: Request, error: str | None = None, product: str | None = None):
        # ?product={id} (from the Products page ✏️ Edit link) preselects
        # that product in the price form and highlights its row.
        try:
            highlight_id = int(product) if product else None
        except ValueError:
            highlight_id = None
        await admin_tid(request)
        async with session_factory() as session:
            prices = (await session.execute(select(ProductPrice).order_by(ProductPrice.id.desc()).limit(100))).scalars().all()
            rows = []
            for pr in prices:
                prod = await session.get(Product, pr.product_id)
                rows.append({
                    "product_id": pr.product_id,
                    "product": prod.name if prod else f"#{pr.product_id}",
                    "min_qty": str(pr.min_qty), "max_qty": str(pr.max_qty),
                    "buy_price": money_str(pr.buy_price) if pr.buy_price is not None else "not set",
                    "sell_rate": money_str(pr.sell_rate) if pr.sell_rate is not None else "not set",
                    "active": "yes" if pr.is_active else "no",
                })
            products = await products_svc.list_products(session, active_only=False)
        extra_ctx = {}
        if highlight_id is not None:
            extra_ctx = {"form_defaults": {"product_id": str(highlight_id)},
                         "highlight_id": highlight_id}
        return render(request, "table.html", **_table(
            "Pricing", [("product_id", "ID"), ("product", "Product"), ("min_qty", "Min qty"), ("max_qty", "Max qty"),
                        ("buy_price", "Buy price BDT"), ("sell_rate", "Sell rate BDT"),
                        ("active", "Active")], rows),
            error=error, **extra_ctx,
            add_form="/pricing/add",
            add_fields=[("product_id", "Product ID (see ID column)"), ("buy_price", "Buy price (blank = keep current)"),
                        ("sell_rate", "Sell rate (blank = keep current)"),
                        ("min_qty", "Min qty (blank = keep current)"), ("max_qty", "Max qty (blank = keep current)")])

    @app.get("/price-history", response_class=HTMLResponse)
    async def price_history_page(request: Request):
        """Smart batch 4 #38 — who changed which price, when. Rows come
        from the price_change_log written by products.set_price."""
        await admin_tid(request)
        async with session_factory() as session:
            logs = (await session.execute(
                select(PriceChangeLog).order_by(PriceChangeLog.id.desc()).limit(200)
            )).scalars().all()
            rows = []
            for log in logs:
                product = await session.get(Product, log.product_id)
                rows.append({
                    "product": product.name if product else f"#{log.product_id}",
                    "changed_by": str(log.changed_by or "—"),
                    "old_buy": money_str(log.old_buy_price) if log.old_buy_price is not None else "—",
                    "new_buy": money_str(log.new_buy_price) if log.new_buy_price is not None else "—",
                    "old_sell": money_str(log.old_sell_rate) if log.old_sell_rate is not None else "—",
                    "new_sell": money_str(log.new_sell_rate) if log.new_sell_rate is not None else "—",
                    "when": _fmt(log.created_at),
                })
        return render(request, "table.html", **_table(
            "Price History", [("product", "Product"), ("changed_by", "Changed by"),
                            ("old_buy", "Old buy BDT"), ("new_buy", "New buy BDT"),
                            ("old_sell", "Old sell BDT"), ("new_sell", "New sell BDT"),
                            ("when", "When")], rows))

    @app.post("/pricing/add")
    async def pricing_add(
        request: Request, product_id: str = Form(...), buy_price: str = Form(""),
        sell_rate: str = Form(""), min_qty: str = Form(""), max_qty: str = Form(""),
    ):
        # NOTE: min/max default to "" (keep current), NOT "1"/"1000".
        # A form submission that omits those fields must not silently
        # reset them — that is how the six Play Points Account rows got
        # Max qty 1000 instead of 10 on 1 Dec (browser left them blank,
        # FastAPI filled the old "1000" default).
        tid = await require_perm(request, "pricing.manage")
        try:
            pid = int(product_id.strip())
        except ValueError:
            return await pricing_page(request, error="Product ID must be a number.")
        try:
            async with session_factory() as session:
                await products_svc.set_price(
                    session, pid,
                    buy_price=buy_price.strip() or None,
                    sell_rate=sell_rate.strip() or None,
                    min_qty=min_qty.strip() or None,
                    max_qty=max_qty.strip() or None,
                    changed_by=tid,
                )
                product = await session.get(Product, pid)
                price = await products_svc.get_active_price(session, pid)
        except (ValueError, AlreadyProcessedError) as exc:
            return await pricing_page(request, error=str(exc))
        # Price-change announcement (smart batch 3 #34): the Main group
        # hears about new/changed prices right away.
        if bot is not None and product is not None and price is not None:
            buy_txt = f"Buy {money_str(price.buy_price)} BDT" if price.buy_price is not None else None
            sell_txt = f"Sell {money_str(price.sell_rate)} BDT" if price.sell_rate is not None else None
            parts = " • ".join(p for p in (buy_txt, sell_txt) if p)
            try:
                await bot.send_message(
                    group_posts_svc.main_group_chat_id(),
                    f"💰 Price update — {product.name}\n{parts}\n🛒 Order now: @playpointbd_official_bot",
                )
            except Exception as exc:  # noqa: BLE001 - best effort
                logger.warning("price announce failed: %s", exc)
        return RedirectResponse("/pricing", status_code=303)

    # ---------------------------------------------------------------- transactions
    @app.get("/transactions", response_class=HTMLResponse)
    async def transactions_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            txns = await wallet_svc.list_transactions(session, limit=100)
        rows = [{
            "transaction_id": t.transaction_id, "user_id": t.user_id,
            "kind": t.kind, "amount": money_str(t.amount),
            "status": t.status, "created": _fmt(t.created_at),
        } for t in txns]
        return render(request, "table.html", **_table(
            "Transactions", [("transaction_id", "Transaction"), ("user_id", "User ID"),
                             ("kind", "Kind"), ("amount", "Amount BDT"), ("status", "Status"),
                             ("created", "Created")], rows),
            export_url="/transactions/export")

    # ---------------------------------------------------------------- cancellations
    @app.get("/cancellations", response_class=HTMLResponse)
    async def cancellations_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            reqs = (await session.execute(
                select(CancellationRequest).order_by(CancellationRequest.id.desc()).limit(100)
            )).scalars().all()
            rows = []
            for r in reqs:
                order = await session.get(Order, r.order_id)
                rows.append({
                    "id": r.id, "order": order.order_number if order else f"#{r.order_id}",
                    "reason": (r.reason or "")[:60], "status": r.status,
                    "created": _fmt(r.created_at), "url": f"/cancellations/{r.id}",
                    **_list_action_buttons(
                        f"/cancellations/{r.id}/approve" if r.status == "pending" else None,
                        f"/cancellations/{r.id}/reject" if r.status == "pending" else None,
                        "/cancellations"),
                })
        return render(request, "table.html", **_table(
            "Cancellation Requests", [("id", "ID"), ("order", "Order"), ("reason", "Reason"),
                                      ("status", "Status"), ("created", "Created"),
                                      ("actions", "Actions")], rows))

    @app.get("/cancellations/{req_id}", response_class=HTMLResponse)
    async def cancellation_detail(request: Request, req_id: int, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            req = await session.get(CancellationRequest, req_id)
            if req is None:
                raise HTTPException(404, "not found")
            order = await session.get(Order, req.order_id)
        fields = [("ID", req.id), ("Order", order.order_number if order else "—"),
                  ("User ID", req.user_id), ("Reason", req.reason),
                  ("Status", req.status), ("Created", _fmt(req.created_at))]
        actions = [("Approve cancellation", f"/cancellations/{req.id}/approve", True),
                   ("Reject cancellation", f"/cancellations/{req.id}/reject", True)] if req.status == "pending" else []
        return render(request, "detail.html", title=f"Cancellation #{req.id}", fields=fields, actions=actions,
                      error=error)

    @app.post("/cancellations/{req_id}/approve")
    async def cancellation_approve(request: Request, req_id: int, next: str = Form("")):
        tid = await require_perm(request, "orders.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await orders_svc.review_cancellation(session, req_id, tid, approve=True)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await cancellation_detail(request, req_id, error=str(exc))
        await _notify_user(
            req.user_id, "✅ Your cancellation request was approved — the order has been cancelled.")
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Cancellation #{req_id} approved"), status_code=303)
        return RedirectResponse(
            _with_param(f"/cancellations/{req_id}", "msg", f"Cancellation #{req_id} approved"),
            status_code=303)

    @app.post("/cancellations/{req_id}/reject")
    async def cancellation_reject(request: Request, req_id: int, next: str = Form("")):
        tid = await require_perm(request, "orders.approve")
        back = _safe_next(next)
        try:
            async with session_factory() as session:
                req = await orders_svc.review_cancellation(session, req_id, tid, approve=False)
        except (ValueError, AlreadyProcessedError) as exc:
            if back:
                return RedirectResponse(_with_param(back, "error", str(exc)), status_code=303)
            return await cancellation_detail(request, req_id, error=str(exc))
        await _notify_user(
            req.user_id, "❌ Your cancellation request was rejected — the order stays active.")
        if back:
            return RedirectResponse(_with_param(back, "msg", f"Cancellation #{req_id} rejected"), status_code=303)
        return RedirectResponse(
            _with_param(f"/cancellations/{req_id}", "msg", f"Cancellation #{req_id} rejected"),
            status_code=303)

    # ---------------------------------------------------------------- announcements / support
    @app.get("/announcements", response_class=HTMLResponse)
    async def announcements_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            rows_db = (await session.execute(
                select(Announcement).order_by(Announcement.id.desc()).limit(50)
            )).scalars().all()
        rows = [{"title": a.title, "body": (a.body or "")[:80],
                 "active": "yes" if a.is_active else "no",
                 "scheduled": _fmt(a.scheduled_at) if a.scheduled_at else "—",
                 "sent": _fmt(a.sent_at) if a.sent_at else "—",
                 "created": _fmt(a.created_at)}
                for a in rows_db]
        return render(request, "table.html", **_table(
            "Announcements", [("title", "Title"), ("body", "Body"),
                              ("active", "Active"), ("scheduled", "Scheduled for"),
                              ("sent", "Sent at"), ("created", "Created")], rows),
            add_form="/announcements/add",
            add_fields=[("title", "Title"), ("body", "Message"),
                        ("scheduled_at", "Send at (optional, Dhaka time)",
                         "datetime-local")])

    @app.post("/announcements/add")
    async def announcement_add(request: Request, title: str = Form(...), body: str = Form(...),
                               scheduled_at: str = Form("")):
        tid = await require_perm(request, "announcements.manage")
        # Smart batch 4 #49 — a scheduled time (Dhaka, from the
        # datetime-local input) keeps the announcement hidden until the
        # scheduler posts it to the Main group at that time. Empty =
        # immediate, as before (visible in the bot menu right away).
        when = None
        if (scheduled_at or "").strip():
            try:
                naive = datetime.strptime(scheduled_at.strip(), "%Y-%m-%dT%H:%M")
            except ValueError:
                return RedirectResponse("/announcements", status_code=303)
            dhaka = ZoneInfo("Asia/Dhaka")
            when = naive.replace(tzinfo=dhaka).astimezone(timezone.utc)
        async with session_factory() as session:
            session.add(Announcement(title=title.strip(), body=body.strip(), created_by=tid,
                                     is_active=when is None, scheduled_at=when))
            await session.commit()
        return RedirectResponse("/announcements", status_code=303)

    # ---------------------------------------------------------------- broadcast
    @app.get("/broadcast", response_class=HTMLResponse)
    async def broadcast_page(request: Request):
        """Notify ALL users: the admin writes one message (English +
        Bangla) and every active user gets it as a bot DM in their own
        language. History below shows what went out and how many got it."""
        await admin_tid(request)
        async with session_factory() as session:
            total = (await session.execute(
                select(func.count()).select_from(User).where(User.status == "active")
            )).scalar_one()
            rows_db = (await session.execute(
                select(BroadcastLog).order_by(BroadcastLog.id.desc()).limit(20)
            )).scalars().all()
        logs = [{"text": (b.text_en or "")[:80],
                 "status": b.status,
                 "total": b.total_count, "sent": b.sent_count,
                 "failed": b.failed_count,
                 "created": _fmt(b.created_at)} for b in rows_db]
        return render(request, "broadcast.html", title="Broadcast",
                      user_count=total, logs=logs,
                      msg=request.query_params.get("msg"),
                      error=request.query_params.get("error"))

    @app.post("/broadcast/send")
    async def broadcast_send(request: Request, text_en: str = Form(""),
                             text_bn: str = Form("")):
        tid = await require_perm(request, "announcements.manage")
        text_en = text_en.strip()
        text_bn = text_bn.strip()
        if not text_en and not text_bn:
            return RedirectResponse(
                _with_param("/broadcast", "error",
                            "Write the message first — English or Bangla."),
                status_code=303)
        # Only one language given: use it for both.
        if not text_en:
            text_en = text_bn
        if not text_bn:
            text_bn = text_en
        if bot is None:
            return RedirectResponse(
                _with_param("/broadcast", "error", "Bot is not connected."),
                status_code=303)
        async with session_factory() as session:
            total = (await session.execute(
                select(func.count()).select_from(User).where(User.status == "active")
            )).scalar_one()
            log = BroadcastLog(text_en=text_en, text_bn=text_bn,
                               status="sending", total_count=total,
                               created_by=tid)
            session.add(log)
            await session.commit()
            log_id = log.id
        # Send in the background so the page answers at once; the history
        # table shows sent/failed counts when it finishes.
        asyncio.create_task(
            broadcast_svc.run_broadcast(bot, session_factory, log_id, text_en, text_bn)
        )
        return RedirectResponse(
            _with_param("/broadcast", "msg",
                        f"Broadcast started — sending to {total} users."),
            status_code=303)

    # ---------------------------------------------------------------- ready messages
    @app.get("/ready-messages", response_class=HTMLResponse)
    async def ready_messages_page(request: Request, to: str = ""):
        """Ready-made messages the admin sends users in one tap (owner
        order 1 Dec 2026 — many login-step texts, Free Items first).
        ``?to=<telegram_id>`` pre-selects the user (e.g. from a user
        profile or an order). No Telegram ID typing — pick a name."""
        await admin_tid(request)
        async with session_factory() as session:
            rows = await ready_svc.list_all(session)
            all_users = (await session.execute(
                select(User).order_by(User.id))).scalars().all()
        groups: dict[str, list] = {}
        for m in rows:
            groups.setdefault(m.category, []).append(m)
        users = [{
            "telegram_id": u.telegram_id,
            "label": f"{u.first_name or u.username or '-'}"
                     f" (@{u.username}) · {u.telegram_id}" if u.username
                     else f"{u.first_name or '-'} · {u.telegram_id}",
        } for u in all_users]
        return render(request, "ready_messages.html", title="Ready Messages",
                      groups=[{"category": c, "messages": ms} for c, ms in groups.items()],
                      prefill_to=to.strip(), users=users)

    @app.post("/ready-messages/add")
    async def ready_message_add(
        request: Request, key: str = Form(...), category: str = Form("General"),
        title: str = Form(...), text_en: str = Form(...), text_bn: str = Form(""),
    ):
        await require_perm(request, "announcements.manage")
        try:
            async with session_factory() as session:
                await ready_svc.create_message(session, key, category, title, text_en, text_bn)
        except Exception as exc:
            return RedirectResponse(_with_param("/ready-messages", "error", str(exc)), status_code=303)
        return RedirectResponse(_with_param("/ready-messages", "msg", "Ready message added"), status_code=303)

    @app.get("/ready-messages/{msg_id}/edit", response_class=HTMLResponse)
    async def ready_message_edit_page(request: Request, msg_id: int):
        await admin_tid(request)
        async with session_factory() as session:
            row = await ready_svc.get_message(session, msg_id)
        if row is None:
            raise HTTPException(404, "not found")
        return render(request, "ready_message_form.html", title="Edit Ready Message", row=row)

    @app.post("/ready-messages/{msg_id}/edit")
    async def ready_message_edit(
        request: Request, msg_id: int, category: str = Form("General"),
        title: str = Form(...), text_en: str = Form(...), text_bn: str = Form(""),
    ):
        await require_perm(request, "announcements.manage")
        async with session_factory() as session:
            row = await ready_svc.update_message(
                session, msg_id, category=category.strip() or "General",
                title=title.strip(), text_en=text_en.strip(), text_bn=text_bn.strip(),
            )
        if row is None:
            raise HTTPException(404, "not found")
        return RedirectResponse(_with_param("/ready-messages", "msg", "Ready message saved"), status_code=303)

    @app.post("/ready-messages/{msg_id}/toggle")
    async def ready_message_toggle(request: Request, msg_id: int):
        await require_perm(request, "announcements.manage")
        async with session_factory() as session:
            row = await ready_svc.get_message(session, msg_id)
            if row is not None:
                await ready_svc.set_active(session, msg_id, not row.is_active)
        return RedirectResponse("/ready-messages", status_code=303)

    @app.post("/ready-messages/{msg_id}/delete")
    async def ready_message_delete(request: Request, msg_id: int):
        await require_perm(request, "announcements.manage")
        async with session_factory() as session:
            await ready_svc.delete_message(session, msg_id)
        return RedirectResponse("/ready-messages", status_code=303)

    @app.post("/ready-messages/send-custom")
    async def ready_message_send_custom(
        request: Request, telegram_id: str = Form(""), text: str = Form(""),
    ):
        """Send a free-typed custom message to any user (owner order
        1 Dec 2026). The text goes out EXACTLY as written — no
        translation, no template. Same picker + permission as the
        template send route."""
        await require_perm(request, "announcements.manage")
        try:
            target = int(telegram_id.strip())
        except ValueError:
            return RedirectResponse(_with_param("/ready-messages", "error", "Choose a user first."), status_code=303)
        text = text.strip()
        if not text:
            return RedirectResponse(
                _with_param(f"/ready-messages?to={target}", "error", "Write a message first."),
                status_code=303)
        if bot is None:
            return RedirectResponse(_with_param("/ready-messages", "error", "Bot is not connected."), status_code=303)
        try:
            async with session_factory() as session:
                user = await users_svc.get_user_by_telegram(session, target)
            if user is not None:
                await _notify_user(user.id, text)
            else:
                await bot.send_message(target, text)
        except Exception:
            return RedirectResponse(_with_param("/ready-messages", "error", "Could not send — the user may not have started the bot."), status_code=303)
        return RedirectResponse(
            _with_param(f"/ready-messages?to={target}", "msg", f"Custom message sent to {target}"),
            status_code=303)

    @app.post("/ready-messages/{msg_id}/send")
    async def ready_message_send(request: Request, msg_id: int, telegram_id: str = Form(...)):
        """Send one ready message to any user by Telegram ID, in their
        language (falls back to English for users who never /start-ed)."""
        await require_perm(request, "announcements.manage")
        try:
            target = int(telegram_id.strip())
        except ValueError:
            return RedirectResponse(_with_param("/ready-messages", "error", "Choose a user first."), status_code=303)
        async with session_factory() as session:
            row = await ready_svc.get_message(session, msg_id)
            user = await users_svc.get_user_by_telegram(session, target)
        if row is None:
            raise HTTPException(404, "not found")
        if bot is None:
            return RedirectResponse(_with_param("/ready-messages", "error", "Bot is not connected."), status_code=303)
        try:
            if user is not None:
                await _notify_user(user.id, ready_svc.text_for(user.language, row))
            else:
                await bot.send_message(target, row.text_en)
        except Exception:
            return RedirectResponse(_with_param("/ready-messages", "error", "Could not send — the user may not have started the bot."), status_code=303)
        return RedirectResponse(_with_param("/ready-messages", "msg", f"Sent '{row.title}' to {target}"), status_code=303)

    @app.get("/support", response_class=HTMLResponse)
    async def support_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            tickets = (await session.execute(
                select(SupportTicket).order_by(SupportTicket.id.desc()).limit(100)
            )).scalars().all()
        rows = [{
            "id": t.id, "user_id": t.user_id, "subject": t.subject,
            "status": t.status, "created": _fmt(t.created_at),
            "url": f"/support/{t.id}",
        } for t in tickets]
        return render(request, "table.html", **_table(
            "Support Tickets", [("id", "ID"), ("user_id", "User ID"), ("subject", "Subject"),
                                ("status", "Status"), ("created", "Created")], rows))

    @app.get("/support/{ticket_id}", response_class=HTMLResponse)
    async def support_detail(request: Request, ticket_id: int):
        await admin_tid(request)
        async with session_factory() as session:
            ticket = await session.get(SupportTicket, ticket_id)
            if ticket is None:
                raise HTTPException(404, "not found")
        fields = [("ID", ticket.id), ("User ID", ticket.user_id),
                  ("Subject", ticket.subject), ("Message", ticket.message),
                  ("Status", ticket.status),
                  ("Admin reply", ticket.admin_reply or "—"),
                  ("Created", _fmt(ticket.created_at))]
        actions = [("Close ticket", f"/support/{ticket.id}/close", True)] if ticket.status != "closed" else []
        return render(request, "detail.html", title=f"Ticket #{ticket.id}",
                      fields=fields, actions=actions,
                      reply_form=f"/support/{ticket.id}/reply")

    @app.post("/support/{ticket_id}/reply")
    async def support_reply(request: Request, ticket_id: int, reply: str = Form(...)):
        tid = await require_perm(request, "support.answer")
        async with session_factory() as session:
            ticket = await session.get(SupportTicket, ticket_id)
            if ticket is None:
                raise HTTPException(404, "not found")
            ticket.admin_reply = reply.strip()
            ticket.status = "answered"
            await session.commit()
            await admin_svc.audit(session, tid, "support.answer", f"ticket={ticket_id}")
        return RedirectResponse(f"/support/{ticket_id}", status_code=303)

    @app.post("/support/{ticket_id}/close")
    async def support_close(request: Request, ticket_id: int):
        await require_perm(request, "support.answer")
        async with session_factory() as session:
            ticket = await session.get(SupportTicket, ticket_id)
            if ticket is None:
                raise HTTPException(404, "not found")
            ticket.status = "closed"
            await session.commit()
        return RedirectResponse(f"/support/{ticket_id}", status_code=303)

    # ---------------------------------------------------------------- reports
    @app.get("/reports", response_class=HTMLResponse)
    async def reports_page(request: Request):
        await admin_tid(request)
        # Audit fix (4 Dec 2026): "Today" is a Dhaka day — the old
        # server-local now() is UTC on Render, so 00:00–05:59 Dhaka
        # activity counted in the wrong day.
        now = dhaka_now()
        async with session_factory() as session:
            stats = await admin_svc.admin_stats(session)
            daily = await reports_svc.daily_report(session, now)
            monthly = await reports_svc.monthly_report(session, now.year, now.month)
        fields = [
            ("Today — orders", daily["orders"]),
            ("Today — completed", daily["completed_orders"]),
            ("Today — volume (BDT)", daily["completed_volume_bdt"]),
            ("Today — new users", daily["new_users"]),
            ("Month — orders", monthly["orders"]),
            ("Month — completed", monthly["completed_orders"]),
            ("Month — volume (BDT)", monthly["completed_volume_bdt"]),
            ("Total users", stats["users"]),
            ("Total orders", stats["orders"]),
        ]
        return render(request, "detail.html", title="Reports & Analytics",
                      fields=fields, actions=[],
                      downloads=[("Orders CSV", "/reports/orders.csv"),
                                 ("Transactions CSV", "/reports/transactions.csv"),
                                 ("Users CSV", "/reports/users.csv")])

    @app.get("/reports/orders.csv")
    async def reports_orders_csv(request: Request):
        await require_perm(request, "reports.export")
        async with session_factory() as session:
            content = await reports_svc.orders_csv(session)
        from fastapi.responses import PlainTextResponse  # noqa: PLC0415
        return PlainTextResponse(content, media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=orders.csv"})

    @app.get("/reports/transactions.csv")
    async def reports_transactions_csv(request: Request):
        await require_perm(request, "reports.export")
        async with session_factory() as session:
            content = await reports_svc.transactions_csv(session)
        from fastapi.responses import PlainTextResponse  # noqa: PLC0415
        return PlainTextResponse(content, media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=transactions.csv"})

    @app.get("/reports/users.csv")
    async def reports_users_csv(request: Request):
        await require_perm(request, "reports.export")
        async with session_factory() as session:
            content = await reports_svc.users_csv(session)
        from fastapi.responses import PlainTextResponse  # noqa: PLC0415
        return PlainTextResponse(content, media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=users.csv"})

    # ---------------------------------------------------------------- roles
    @app.get("/roles", response_class=HTMLResponse)
    async def roles_page(request: Request, error: str | None = None):
        await admin_tid(request)
        async with session_factory() as session:
            roles = (await session.execute(select(Role).order_by(Role.id))).scalars().all()
            admins = (await session.execute(
                select(Admin, User).join(User, User.id == Admin.user_id).order_by(Admin.id)
            )).all()
            role_map = {}
            for admin_id, role_name in (await session.execute(
                select(AdminRole.admin_id, Role.name)
                .join(Role, Role.id == AdminRole.role_id)
            )).all():
                role_map.setdefault(admin_id, []).append(role_name)
        rows = [{"name": r.name, "description": r.description or "—"} for r in roles]
        admin_rows = [{
            "telegram_id": str(u.telegram_id), "username": f"@{u.username}" if u.username else "—",
            "roles": ", ".join(role_map.get(a.id, [])) or "—",
        } for a, u in admins]
        return render(request, "table.html", **_table(
            "Admin Roles", [("name", "Role"), ("description", "Description")], rows),
            error=error,
            sub_table=_table("Current admins", [("telegram_id", "Telegram ID"),
                                                ("username", "Username"), ("roles", "Roles")], admin_rows),
            add_form="/roles/grant",
            add_fields=[("telegram_id", "Telegram ID"), ("role", "Role (super_admin / admin / order_manager / finance_manager / support_manager)")])

    @app.post("/roles/grant")
    async def role_grant(request: Request, telegram_id: str = Form(...), role: str = Form(...)):
        tid = await require_perm(request, "roles.manage")
        try:
            target_id = int(telegram_id.strip())
        except ValueError:
            return await roles_page(request, error="Telegram ID must be a number.")
        try:
            async with session_factory() as session:
                # grant_role creates the user row (and the admin row, with
                # added_by = the granting admin) when the Telegram ID is
                # not registered yet — the grant used to crash with a 500.
                await admin_svc.grant_role(session, target_id, role.strip(), granted_by=tid)
                await admin_svc.audit(session, tid, "roles.grant", f"user={telegram_id} role={role}")
        except (ValueError, AlreadyProcessedError) as exc:
            return await roles_page(request, error=str(exc))
        return RedirectResponse("/roles", status_code=303)

    # ---------------------------------------------------------------- notifications
    @app.get("/notifications", response_class=HTMLResponse)
    async def notifications_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            notes = (await session.execute(
                select(Notification).order_by(Notification.id.desc()).limit(50)
            )).scalars().all()
        rows = [{"user_id": n.user_id, "title": n.title,
                 "read": "yes" if n.is_read else "no", "created": _fmt(n.created_at)}
                for n in notes]
        return render(request, "table.html", **_table(
            "Notifications", [("user_id", "User ID"), ("title", "Title"),
                              ("read", "Read"), ("created", "Created")], rows),
            add_form="/notifications/broadcast",
            add_fields=[("title", "Title"), ("body", "Message (sent to ALL users)")])

    @app.post("/notifications/broadcast")
    async def notification_broadcast(
        request: Request, title: str = Form(...), body: str = Form(...),
    ):
        tid = await require_perm(request, "announcements.manage")
        async with session_factory() as session:
            users = (await session.execute(select(User.id))).scalars().all()
            for uid in users:
                session.add(Notification(user_id=uid, title=title.strip(), body=body.strip()))
            await session.commit()
            await admin_svc.audit(session, tid, "notifications.broadcast", title.strip())
        return RedirectResponse("/notifications", status_code=303)

    # ---------------------------------------------------------------- system / logs / backup
    @app.get("/system", response_class=HTMLResponse)
    async def system_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            settings_rows = (await session.execute(
                select(SystemSetting).order_by(SystemSetting.key)
            )).scalars().all()
            fee = await admin_svc.get_fee(session)
        fields = [(s.key, s.value) for s in settings_rows]
        return render(request, "detail.html", title="System Settings",
                      fields=fields, actions=[],
                      fee_form={"action": "/system/fee", "value": str(fee)},
                      toggle_maintenance=True)

    @app.post("/system/fee")
    async def system_fee(request: Request, fee_bdt: str = Form("0")):
        """Transaction fee in BDT (smart batch 2 #26). 0 = no fee.
        The bot shows and applies it on buy/sell confirms."""
        tid = await require_perm(request, "system.manage")
        from app.utils import to_decimal  # noqa: PLC0415

        try:
            fee = to_decimal(fee_bdt)
        except Exception:
            return RedirectResponse("/system", status_code=303)
        if fee < 0:
            fee = Decimal("0")
        async with session_factory() as session:
            await admin_svc.set_setting(session, "fee_bdt", str(fee), "Transaction fee in BDT")
            await admin_svc.audit(session, tid, "system.fee", f"fee_bdt={fee}")
        return RedirectResponse("/system", status_code=303)

    @app.post("/system/maintenance")
    async def system_maintenance(request: Request, value: str = Form(...)):
        tid = await require_perm(request, "system.manage")
        async with session_factory() as session:
            await admin_svc.set_setting(session, "maintenance_mode", value)
            await admin_svc.audit(session, tid, "system.maintenance", value)
        return RedirectResponse("/system", status_code=303)

    @app.get("/security-logs", response_class=HTMLResponse)
    async def security_logs_page(request: Request):
        await admin_tid(request)
        async with session_factory() as session:
            logs = (await session.execute(
                select(ActivityLog).order_by(ActivityLog.id.desc()).limit(200)
            )).scalars().all()
        rows = [{"user_id": l.user_id or "—", "action": l.action,
                 "details": (l.details or "")[:80], "created": _fmt(l.created_at)}
                for l in logs]
        return render(request, "table.html", **_table(
            "Security & Activity Logs", [("user_id", "User ID"), ("action", "Action"),
                                         ("details", "Details"), ("created", "Created")], rows))

    @app.get("/backup", response_class=HTMLResponse)
    async def backup_page(request: Request):
        await admin_tid(request)
        db_url = settings.database_url
        db_path = None
        if db_url.startswith("sqlite"):
            db_path = db_url.split("sqlite+aiosqlite:///")[-1].split("?")[0]
        # Smart batch 4 #40 — weekly auto-backups (Sundays 22:00, last 4
        # kept in <db_dir>/backups/), each downloadable.
        backups = []
        if db_path:
            folder = Path(db_path).parent / "backups"
            if folder.is_dir():
                for f in sorted(folder.glob("play_point-*.db"), key=lambda p: p.name, reverse=True):
                    backups.append({
                        "name": f.name,
                        "size": f"{f.stat().st_size // 1024} KB",
                        "url": f"/backup/download/{f.name}",
                    })
        return render(request, "detail.html", title="Database Backup",
                      fields=[("Database URL", db_url),
                              ("SQLite file", db_path or "— (PostgreSQL target)"),
                              ("Note", "Backups are taken on demand. For PostgreSQL use pg_dump; for SQLite download the file below. Weekly auto-backups (Sundays 22:00, last 4 kept) are listed below.")],
                      actions=[],
                      downloads=[("Download SQLite database", "/backup/download")] if db_path else [],
                      sub_tables=[_table("Weekly auto-backups", [("name", "File"), ("size", "Size")], backups)] if backups else [])

    @app.get("/backup/download/{name}")
    async def backup_download_named(request: Request, name: str):
        """Download one weekly auto-backup. The name must match the
        scheduler's pattern exactly — no path traversal."""
        await require_perm(request, "system.manage")
        if not re.fullmatch(r"play_point-\d{4}-\d{2}-\d{2}\.db", name or ""):
            raise HTTPException(400, "invalid backup name")
        db_url = settings.database_url
        if not db_url.startswith("sqlite"):
            raise HTTPException(400, "SQLite backup only; use pg_dump for PostgreSQL")
        db_path = db_url.split("sqlite+aiosqlite:///")[-1].split("?")[0]
        path = Path(db_path).parent / "backups" / name
        if not path.exists():
            raise HTTPException(404, "backup not found")
        return FileResponse(str(path), filename=name)

    @app.get("/backup/download")
    async def backup_download(request: Request):
        await require_perm(request, "system.manage")
        db_url = settings.database_url
        if not db_url.startswith("sqlite"):
            raise HTTPException(400, "SQLite backup only; use pg_dump for PostgreSQL")
        db_path = db_url.split("sqlite+aiosqlite:///")[-1].split("?")[0]
        path = Path(db_path)
        if not path.exists():
            raise HTTPException(404, "database file not found")
        copy = Path("data") / f"play_point-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
        copy.parent.mkdir(parents=True, exist_ok=True)
        # Audit fix (4 Dec 2026): the old shutil.copyfile took a raw
        # copy of the live DB (torn mid-write) and left a permanent
        # timestamped copy in data/ on EVERY download. Use SQLite's
        # online backup API for a consistent snapshot, and delete the
        # temp copy once the response is sent.
        import sqlite3  # noqa: PLC0415

        from starlette.background import BackgroundTask  # noqa: PLC0415

        src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(copy)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        return FileResponse(
            str(copy), filename=copy.name,
            background=BackgroundTask(copy.unlink, missing_ok=True),
        )

    return app
