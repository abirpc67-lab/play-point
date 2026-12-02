"""Bangla toggle coverage — remaining untranslated strings (owner order 2 Dec 2026).

The toggle itself works in a real browser (verified 2 Dec ~11:24); this file
pins the strings that were still English in Bangla mode. Static checks: every
UI string the toggle must translate is either an exact PP_I18N key, a
PP_I18N_PH placeholder key, a PP_I18N_PATTERNS match, or a PP_CELL_MAPS entry.
Plus a jsdom run on a real order-detail page (the overview run lives in
test_browser_check_fixes.py).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from app.services import orders as orders_svc
from tests.conftest import make_user
from tests.test_bot_handlers import make_coupon  # noqa: F401
from tests.test_browser_check_fixes import APP_JS, REPO, web_env  # noqa: F401

GPA_GOOD = "GPA.3319-7263-7600-09485"


def _js_block(text: str, marker: str) -> str:
    """The {...} / [...] block starting at marker (brace matching)."""
    start = text.index(marker)
    open_ch = "{" if "{" in marker else "["
    start = text.index(open_ch, start)
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == open_ch:
            depth += 1
        elif ch == ("}" if open_ch == "{" else "]"):
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise AssertionError(f"unbalanced block after {marker!r}")


def _i18n_keys() -> set[str]:
    text = APP_JS.read_text()
    body = _js_block(text, "var PP_I18N = {")
    return set(re.findall(r'"((?:[^"\\]|\\.)*)":', body))


def _placeholder_keys() -> set[str]:
    text = APP_JS.read_text()
    body = _js_block(text, "var PP_I18N_PH = {")
    return set(re.findall(r'"((?:[^"\\]|\\.)*)":', body))


def _patterns() -> list[re.Pattern]:
    text = APP_JS.read_text()
    body = _js_block(text, "var PP_I18N_PATTERNS = [")
    out = []
    for src in re.findall(r"re:\s*/((?:\\.|[^/])*)/", body):
        out.append(re.compile(src.replace("\\/", "/")))
    assert out, "no PP_I18N_PATTERNS parsed"
    return out


def _cell_maps() -> dict[str, set[str]]:
    text = APP_JS.read_text()
    body = _js_block(text, "var PP_CELL_MAPS = {")
    maps: dict[str, set[str]] = {}
    for col, val in re.findall(r'"(\w[^"]*)":\s*(\{[^}]*\}|PP_KIND_BN)', body):
        if val == "PP_KIND_BN":
            kind_body = _js_block(text, "var PP_KIND_BN = {")
            maps[col] = set(re.findall(r'"((?:[^"\\]|\\.)*)":', kind_body))
        else:
            maps[col] = set(re.findall(r'"((?:[^"\\]|\\.)*)":', val))
    assert maps, "no PP_CELL_MAPS parsed"
    return maps


def _covered(s: str, keys: set[str], ph_keys: set[str],
             patterns: list[re.Pattern], cell_maps: dict[str, set[str]]) -> bool:
    if s in keys or s in ph_keys:
        return True
    if any(p.search(s) for p in patterns):
        return True
    return any(s in values for values in cell_maps.values())


# Task item 1 — "Signed in as {id}" is a pattern (the ID stays as-is).
# Task item 2 — auto-refresh notice. Task item 3 — footer.
# Task item 4 — "View all →" links. Task item 5 — search placeholders.
# Task item 6 — sell/buy kind cells. Task item 7 — unread counts.
# Task item 8 — mixed headings + chart subtitles.
DICT_STRINGS = [
    "🔄 Auto-refresh on — numbers update every minute, no reload needed.",
    "All numbers come from the live database — nothing here is hard-coded.",
    "View all →",
    "⚡ Quick Actions · দ্রুত কাজ",
    "💰 Revenue · বিক্রয়",
    "⏳ Pending attention · অপেক্ষমাণ কাজ",
    "Recent orders · সাম্প্রতিক অর্ডার",
    "Messages · Live Inbox",
    "Edit Ready Message",
    "📋 Orders", "👥 Users", "⬇️ Deposits", "⬆️ Withdrawals",
    "One search for everything — order number, TrxID, user name, @username, Telegram ID, account number. Bangla লিখলেও খুঁজবে.",
    "Type something in the search box above to find it.",
    "Last message", "Unread", "Time", "Open", "← All messages", "LIVE",
    "Connected", "Reconnecting…",
    "No messages yet — user-রা bot-এ message করলেই এখানে live দেখাবে.",
    "No messages yet.",
    "— নতুন message আসলেই এখানে দেখাবে (৫ সেকেন্ডে auto-refresh) ·",
    "Admin Dashboard — sign in with your Telegram ID.",
    "Localhost only. Your Telegram ID must be an admin (ADMIN_IDS or an admin role).",
    "Sign in · সাইন ইন", "Telegram ID · টেলিগ্রাম আইডি",
    "Ready-made messages — pick one, copy it or send it to a user in one tap. Texts go out in the user's own language (Bangla / English).",
    "✏️ Custom message — নিজের মতো করে লেখো",
    "Type anything — it goes out exactly as written, no translation.",
    "Message", "Send to user — নাম বেছে নাও (ID লিখতে হবে না)",
    "📩 Send custom message", "📩 Send this message",
    "🎁 Free Items", "💬 General",
    "Ask for login code", "Password incorrect — reset & send new",
    "New password received — trying again", "Tap Yes / Approve on your phone",
    "Working on your account — please wait", "Your free account is ready",
    "Join our groups first", "Payment received", "Order approved",
    "Contact support",
    "📋 Copy EN", "📋 Copy BN", "⏸️ Turn off", "▶️ Turn on", "🗑️ Delete",
    "No ready messages yet.", "Add new · নতুন যোগ করুন",
    "Key (a-z, no spaces — যেমন: fa_ask_email)", "Title",
    "English text", "Bangla text", "➕ Add message", "Key (can't change)",
    "💾 Save", "⬅️ Back", "Message — English",
    "Payment screenshot · পেমেন্টের স্ক্রিনশট",
    "❌ Reject · বাতিল", "❌ Reject",
    "Rejection reason (optional) — the user is told this reason too",
    "🧾 Transaction fee · লেনদেন ফি", "📝 Admin note · অ্যাডমিন নোট",
    "⭐ Rating & 🎂 Birthday · রেটিং ও জন্মদিন",
    "Steps · ধাপগুলো",
    "1 · Request received", "2 · Code — received ✅", "2 · Code — requested…",
    "2 · Code (only if Google asks)", "3 · Logged out on your phone",
    "4 · Approved",
    "🔑 Code চাই — Google যা code চায়", "🔢 6-digit code", "📱 ফোনে Yes",
    "🔑 Backup code", "❓ অন্য code", "🚪 Logout",
    "❌ Password ভুল — ভুল হলে এটা চাপো", "❌ Password ভুল — নতুন password চাও",
    "📩 Ready message পাঠাও — ১ tap-এ",
    "Reply · উত্তর দিন", "Reply", "Send reply", "Save",
    "Value (true / false)",
    "Min qty", "Max qty", "Buy price BDT", "Sell rate BDT",
    "Buy price BDT (optional)", "Buy total BDT", "Buy total",
    "Active", "active", "suspended",
    "Transaction", "Direction", "Reason", "File", "Size", "Role",
    "Scheduled for", "Send at (optional, Dhaka time)",
    "Account (full)", "Account Name", "Account name", "Account number",
    "Admin reply", "Method name", "Product name",
    "Product ID (see ID column)",
    "Buy price (blank = keep current)", "Sell rate (blank = keep current)",
    "Min qty (blank = keep current)", "Max qty (blank = keep current)",
    "Kind (buy / play_credit / gpc)",
    "Role (super_admin / admin / order_manager / finance_manager / support_manager)",
    "Message (sent to ALL users)",
    "Current admins", "Free account requests", "Recent orders",
    "Wallet transactions", "Status history", "Weekly auto-backups",
    "Order screenshot · Budget & history screenshot",
    "📧 Buyer email", "💬 Open in Telegram", "Approve cancellation",
    "Today — completed", "Today — volume (BDT)", "Today — new users",
    "Month — orders", "Month — completed", "Month — volume (BDT)",
    "Total users", "Total orders",
    "Orders CSV", "Transactions CSV", "Users CSV",
    "Changed by", "Old buy BDT", "New buy BDT", "Old sell BDT", "New sell BDT",
    "📷 attached — see below",
    "Yes — already used on another record, check before approving.",
    "No — not used before",
    "✅ Yes", "❌ Not yet", "FREE",
    "Avira Phantom VPN — no accounts left to give away",
    "Free item out of stock",
    "— no rating (0/5)",
    "Sent ✅", "Failed ❌", "sending", "done",
]

PATTERN_STRINGS = [
    "Signed in as 8502501681",
    "👤 Admin: 8502501681",
    "Deposit #4", "Withdrawal #2", "Cancellation #1", "Ticket #5",
    "Order PP-20261202-123456", "Free Account FA-3", "User 8502501681",
    "Chat · @abir2534",
    "3 unread message(s) • ⏳ 2h 5m",
    "sell • 60.00 BDT • ⏳ 5m",
    "buy • 100.00 BDT • ⏳ 3h 20m",
    "quick_sell • 45.00 BDT • ⏳ 2d 5h",
    "ref AB12CD34EF • ⏳ 1h 5m",
    "Order PP-20261202-123456 • wrong number • ⏳ 2d 5h",
    "013••••••510 • ⏳ 5m",
    "@abir2534 • test@example.com • ⏳ 5m",
    "5 left",
    "3 / 5 shown",
    'No results for "abc".',
    "Other orders by this user · @abir2534",
    "✏️ Edit — Ask for login code",
    "সাম্প্রতিক অর্ডারগুলোর মোট টাকা · last 8 orders",
    "স্ট্যাটাস অনুযায়ী অর্ডার · last 8 orders",
    "গত ৭ দিনের বিক্রয় · approved + completed orders",
    "6-digit verification code → ⏳ waiting…",
    "Tap Yes / Approve on your phone → ⏳ waiting…",
    "•••••••• ❌ WRONG (attempts: 2)",
    "📣 নতুন Broadcast — 11 জন active user",
    "5m", "3h 20m", "2d 5h",
]

PLACEHOLDER_STRINGS = [
    "🔍 Search order / user / TrxID…",
    "🔍 Search menu… / মেনু খুঁজুন…",
    "Search… / খুঁজুন…",
    "🔍 Filter this list… / এই তালিকা ফিল্টার করুন…",
]

CELL_VALUES = [
    ("Kind", "buy"), ("Kind", "sell"), ("Kind", "quick_sell"),
    ("Kind", "deposit"), ("Kind", "withdrawal"), ("Kind", "sell_credit"),
    ("Kind", "sell_pending"), ("Kind", "sell_release"),
    ("Kind", "refund"), ("Kind", "adjustment"),
    ("Kind", "play_credit"), ("Kind", "gpc"),
    ("Category", "coupon"), ("Category", "playpass_offer"),
    ("Category", "point_sell"), ("Category", "star"),
    ("Direction", "in"), ("Direction", "out"),
    ("Active", "yes"), ("Active", "no"),
    ("Buy price BDT", "not set"), ("Sell rate BDT", "not set"),
]


def test_lang_dictionary_covers_task_strings():
    """Every string from the 2 Dec coverage task has a dictionary entry,
    a placeholder entry, a matching pattern, or a cell-map entry."""
    keys = _i18n_keys()
    ph_keys = _placeholder_keys()
    patterns = _patterns()
    cell_maps = _cell_maps()
    for s in DICT_STRINGS:
        assert s in keys, f"UI string {s!r} has no PP_I18N entry"
    for s in PLACEHOLDER_STRINGS:
        assert s in ph_keys, f"placeholder {s!r} has no PP_I18N_PH entry"
    for s in PATTERN_STRINGS:
        assert any(p.search(s) for p in patterns), f"UI string {s!r} matches no PP_I18N_PATTERNS entry"
    for col, value in CELL_VALUES:
        assert value in cell_maps.get(col, set()), f"cell value {value!r} has no PP_CELL_MAPS[{col!r}] entry"


async def test_lang_toggle_executes_on_order_detail_in_jsdom(web_env, tmp_path):
    """Runs the REAL app.js against a REAL rendered coupon order-detail
    page in jsdom and clicks the toggle: kind cells, GPA ID label, page
    subtitle and placeholders all translate, click again restores.
    Skipped when jsdom is not installed (npm install jsdom --no-save)."""
    client, factory, _ = web_env
    async with factory() as s:
        product = await make_coupon(s, "$1 Coupon", sell_rate="45.00")
        user = await make_user(s, telegram_id=701)
        order = await orders_svc.create_sell_order(
            s, user, "coupon", 1, product_id=product.id,
            payment_reference=GPA_GOOD,
        )
        # A second pending sell order just like the first is refused as a
        # duplicate — approve the first so the second (for the "Other
        # orders by this user" sub-table) can exist.
        order.status = "approved"
        await s.commit()
        await orders_svc.create_sell_order(
            s, user, "coupon", 1, product_id=product.id,
            payment_reference="GPA.3329-3149-1182-89948",
        )
        order_id, order_number = order.id, order.order_number
    page = client.get(f"/orders/{order_id}")
    assert page.status_code == 200, page.text
    assert "sell" in page.text and GPA_GOOD in page.text
    html_path = tmp_path / "order-detail.html"
    html_path.write_text(page.text)
    node_path = ":".join(str(p) for p in
                         [REPO / "node_modules", Path("/tmp/node_modules")]
                         if p.exists())
    env = {"NODE_PATH": node_path, "PATH": "/usr/bin:/bin:/usr/local/bin"}
    result = subprocess.run(
        ["node", "tests/jsdom_toggle_check.js", str(html_path), str(APP_JS),
         f"Order {order_number}", f"অর্ডার {order_number}"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=60,
    )
    if result.returncode == 3:
        pytest.skip("jsdom not installed — run: npm install jsdom --no-save")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout
