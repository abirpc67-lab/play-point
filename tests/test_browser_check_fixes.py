"""Bugs found by the live browser check (2 Dec 2026, ~11:10) and fixed.

Each test here reproduces one live finding against the real rendered
page / real handlers — the old toggle checks only asserted strings
exist, which is why the headline bug shipped.
"""
from __future__ import annotations

import hashlib
import html
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import Settings
from app.database import Base
from app.services import admin as admin_svc
from app.services import free_accounts as free_acct_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import wallet as wallet_svc
from app.web.admin_app import STATIC_VERSION, create_admin_app
from tests.conftest import make_method, make_user
from tests.test_bot_handlers import FakeCallback, FakeMessage, fake_state  # noqa: F401
from tests.test_guided_buy import _accounts_product
from tests.test_payment_proofs import _FakeBot

REPO = Path(__file__).resolve().parent.parent
APP_JS = REPO / "app" / "web" / "static" / "app.js"


@pytest_asyncio.fixture
async def web_env(tmp_path, monkeypatch):
    """A real file DB + TestClient logged in as super admin 999001."""
    from app.services import proofs as proofs_svc  # noqa: PLC0415

    db_path = tmp_path / "web.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(eng, expire_on_commit=False)
    async with factory() as s:
        await admin_svc.ensure_roles_exist(s)
        await admin_svc.bootstrap_super_admin(s, 999001)
    app = create_admin_app(factory, Settings())
    client = TestClient(app)
    resp = client.post("/login", data={"telegram_id": "999001"}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    yield client, factory, tmp_path
    await eng.dispose()


def _i18n_keys() -> set[str]:
    """Keys of the PP_I18N dictionary in app.js (exact UI strings)."""
    text = APP_JS.read_text()
    start = text.index("var PP_I18N = {")
    end = text.index("};", start)
    body = text[start:end]
    return set(re.findall(r'"((?:[^"\\]|\\.)*)":', body))


# ---------------------------------------------------------------- Bug 1: Bangla toggle

def test_static_assets_are_versioned(web_env):
    """Root cause of the toggle bug: /static/app.js had no cache-buster,
    so a browser kept running a stale cached copy (toggleLang undefined)
    against new HTML. Every static URL must carry ?v=<content hash>."""
    client, _, _ = web_env
    page = client.get("/")
    assert page.status_code == 200
    assert f"/static/app.js?v={STATIC_VERSION}" in page.text
    assert f"/static/style.css?v={STATIC_VERSION}" in page.text
    # The version really is the content hash — it changes with the file.
    h = hashlib.sha1()
    for name in ("app.js", "style.css"):
        h.update((REPO / "app" / "web" / "static" / name).read_bytes())
    assert STATIC_VERSION == h.hexdigest()[:8]
    # The login page (its own <head>) is versioned too.
    assert f"/static/app.js?v={STATIC_VERSION}" in client.get("/login").text


def test_lang_dictionary_covers_rendered_nav(web_env):
    """Every sidebar label the toggle must translate is a dictionary key.
    The 2 Dec deploy missed the four bilingual group headers ('Money ·
    টাকা' etc.), so they stayed English even when the toggle worked."""
    client, _, _ = web_env
    page = client.get("/")
    assert page.status_code == 200
    groups = re.findall(r'<div class="nav-group">(.*?)</div>', page.text)
    items = re.findall(
        r'<a href="[^"]*" class="nav-item[^"]*"><span class="nav-icon">.*?</span><span>(.*?)</span>',
        page.text)
    assert groups and items
    keys = _i18n_keys()
    for label in groups + items:
        # The page HTML-escapes & as &amp; — compare the real text.
        assert html.unescape(label) in keys, f"nav label {label!r} has no PP_I18N entry"


def test_lang_toggle_executes_in_jsdom(web_env, tmp_path):
    """Runs the REAL app.js against the REAL rendered page in jsdom and
    clicks the toggle: label flips, UI translates, click again restores.
    Skipped when jsdom is not installed (npm install jsdom --no-save)."""
    client, _, _ = web_env
    html_path = tmp_path / "overview.html"
    html_path.write_text(client.get("/").text)
    node_path = ":".join(str(p) for p in
                         [REPO / "node_modules", Path("/tmp/node_modules")]
                         if p.exists())
    env = {"NODE_PATH": node_path, "PATH": "/usr/bin:/bin:/usr/local/bin"}
    result = subprocess.run(
        ["node", "tests/jsdom_toggle_check.js", str(html_path), str(APP_JS)],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=60,
    )
    if result.returncode == 3:
        pytest.skip("jsdom not installed — run: npm install jsdom --no-save")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout


# ---------------------------------------------------------------- Bug 2: price on buy buttons

def test_package_keyboard_shows_price():
    """The step text promises 'দাম button-এই লেখা আছে' — the button
    must carry the product's real buy_price, never an invented one."""
    from app.bot.keyboards import package_keyboard  # noqa: PLC0415

    p1 = SimpleNamespace(id=11, name="🇺🇸 USA Play Points Account")
    p2 = SimpleNamespace(id=12, name="🇬🇧 UK Play Points Account")
    kb = package_keyboard("en", [p1, p2], prices={11: "50.00", 12: "50.00"})
    texts = [b.text for row in kb.inline_keyboard for b in row]
    assert "📦 🇺🇸 USA Play Points Account — 50.00 BDT" in texts
    assert "📦 🇬🇧 UK Play Points Account — 50.00 BDT" in texts
    # Without prices the old name-only rendering is kept (no fake price).
    kb2 = package_keyboard("en", [p1])
    assert [b.text for row in kb2.inline_keyboard for b in row][0] == "📦 🇺🇸 USA Play Points Account"


async def test_buy_category_buttons_show_price(session, session_factory, fake_state):
    """End to end through cb_buy_category: the country buttons show the
    real 50 BDT buy price."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415

    cat, product = await _accounts_product(session)
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=703)
    await buy_h.cb_buy_category(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert cb.message.edited
    kb = cb.message.edited[0][1]
    texts = [b.text for row in kb.inline_keyboard for b in row]
    assert any("50.00 BDT" in t and "USA" in t for t in texts), texts


# ---------------------------------------------------------------- Bug 3: duplicate wording

async def _dup_order(web_env, ref: str):
    client, factory, _ = web_env
    async with factory() as s:
        method = await make_method(s)
        user = await make_user(s, telegram_id=780, username="dupuser")
        await payments_svc.create_deposit_request(s, user, method.id, "100.00", ref)
        product = await products_svc.create_product(s, "🇺🇸 USA Play Credit", "play_credit")
        await products_svc.set_price(s, product.id, sell_rate="60.00")
        order = await orders_svc.create_sell_order(
            s, user, "play_credit", 1, product_id=product.id, payment_reference=ref)
        await s.commit()
        return client, order.id


async def test_duplicate_trxid_wording_plain(web_env):
    """'⚠️ Already used? No — first time' was confusing. Plain now:
    'Duplicate TrxID? No — not used before' / 'Yes — already used…'."""
    client, order_id = await _dup_order(web_env, "DUP-CHECK1")
    page = client.get(f"/orders/{order_id}")
    assert "⚠️ Duplicate TrxID?" in page.text
    assert "Yes — already used on another record, check before approving." in page.text
    assert "Already used?" not in page.text
    assert "No — first time" not in page.text


async def test_no_duplicate_wording_when_first_time(web_env):
    client, factory, _ = web_env
    async with factory() as s:
        method = await make_method(s)
        user = await make_user(s, telegram_id=781, username="onceuser")
        product = await products_svc.create_product(s, "🇺🇸 USA Play Credit", "play_credit")
        await products_svc.set_price(s, product.id, sell_rate="60.00")
        order = await orders_svc.create_sell_order(
            s, user, "play_credit", 1, product_id=product.id, payment_reference="ONLY-ONCE1")
        await s.commit()
        oid = order.id
    page = client.get(f"/orders/{oid}")
    assert "No — not used before" in page.text


# ---------------------------------------------------------------- Bug 4: BDT on money values

async def test_unit_price_and_subtables_show_bdt(web_env):
    """'Unit price 60.00' had no BDT while Total/Payout did; the user
    profile sub-tables were bare too."""
    client, factory, _ = web_env
    async with factory() as s:
        method = await make_method(s)
        user = await make_user(s, telegram_id=782, username="bdtuser")
        product = await products_svc.create_product(s, "🇺🇸 USA Play Credit", "play_credit")
        await products_svc.set_price(s, product.id, sell_rate="60.00")
        order = await orders_svc.create_sell_order(
            s, user, "play_credit", 1, product_id=product.id, payment_reference="BDT-CHECK1")
        await s.commit()
        oid, uid = order.id, user.id
    page = client.get(f"/orders/{oid}")
    assert "Unit price</th><td>60.00 BDT" in page.text
    profile = client.get(f"/users/{uid}")
    assert "Total BDT" in profile.text
    assert "60.00 BDT" in profile.text


# ---------------------------------------------------------------- Bug 5: Dhaka-time label

async def test_detail_and_list_pages_label_dhaka_time(web_env):
    """Dates are Dhaka-converted in code (_fmt) but nothing said so.
    Detail + list pages now carry the label."""
    client, order_id = await _dup_order(web_env, "DHAKA-LBL1")
    assert "All times shown are Dhaka time (GMT+6)." in client.get(f"/orders/{order_id}").text
    assert "All times shown are Dhaka time (GMT+6)." in client.get("/orders").text
    # A page with no date column gets no (pointless) note.
    assert "All times shown are Dhaka time (GMT+6)." not in client.get("/products").text


# ---------------------------------------------------------------- Bug 6: password display

def test_display_password_strips_label_prefix():
    """FA-3 stored 'Password:abdullah_0695' (user typed the label in).
    Display drops one leading 'Password:' — the stored value is never
    changed. Clean values pass through untouched."""
    assert free_acct_svc.display_password("Password:abdullah_0695") == "abdullah_0695"
    assert free_acct_svc.display_password("password: abdullah_0695") == "abdullah_0695"
    assert free_acct_svc.display_password("abdullah_0695") == "abdullah_0695"
    assert free_acct_svc.display_password(None) == "—"


async def test_free_account_detail_shows_clean_password(web_env):
    client, factory, _ = web_env
    async with factory() as s:
        user = await make_user(s, telegram_id=783, username="fauser")
        req = await free_acct_svc.create_request(
            s, user, None, "fa@example.com", "Password:abdullah_0695")
        await s.commit()
        rid = req.id
    page = client.get(f"/free-accounts/{rid}")
    assert page.status_code == 200
    assert "abdullah_0695" in page.text
    assert "Password:abdullah_0695" not in page.text


# ---------------------------------------------------------------- Bug 7: withdrawal rejection reason

async def _pending_withdrawal(factory, user_tid: int = 784):
    async with factory() as s:
        method = await make_method(s)
        user = await make_user(s, telegram_id=user_tid, username=f"wd{user_tid}")
        fund = await payments_svc.create_deposit_request(s, user, method.id, "500.00", f"FUND{user_tid}")
        await wallet_svc.approve_deposit(s, fund.id, 999001)
        wd = await payments_svc.create_withdrawal_request(s, user, method.id, "80.00", "01712345678")
        await s.commit()
        return wd.id


async def test_withdrawal_reject_with_reason_shows_on_detail(web_env):
    client, factory, _ = web_env
    wd_id = await _pending_withdrawal(factory)
    resp = client.post(f"/withdrawals/{wd_id}/reject",
                       data={"reason": "Wrong number"}, follow_redirects=False)
    assert resp.status_code == 303
    page = client.get(f"/withdrawals/{wd_id}")
    assert "❌ Rejected" in page.text
    assert "Rejection reason" in page.text
    assert "Wrong number" in page.text


async def test_withdrawal_reject_without_reason_shows_no_reason_field(web_env):
    client, factory, _ = web_env
    wd_id = await _pending_withdrawal(factory, user_tid=785)
    resp = client.post(f"/withdrawals/{wd_id}/reject", data={}, follow_redirects=False)
    assert resp.status_code == 303
    page = client.get(f"/withdrawals/{wd_id}")
    assert "❌ Rejected" in page.text
    assert "Rejection reason" not in page.text


async def test_bot_withdrawal_reject_asks_for_reason_then_stores_it(
        session_factory, fake_state):
    """Bot path: Reject asks for the reason first; the typed reason is
    stored as review_note and told to the user."""
    from app.bot.handlers import admin as admin_h  # noqa: PLC0415

    async with session_factory() as s:
        await admin_svc.ensure_roles_exist(s)
        await admin_svc.bootstrap_super_admin(s, 999001)
    wd_id = await _pending_withdrawal(session_factory, user_tid=786)
    bot = _FakeBot()
    cb = FakeCallback(f"admin:wd:reject:{wd_id}", user_id=999001, bot=bot)
    await admin_h.cb_admin_withdrawal_reject(
        cb, lang="en", session_factory=session_factory, state=fake_state)
    assert fake_state.state == admin_h.AdminWithdrawalStates.reason
    assert cb.message.edited and "reason" in cb.message.edited[0][0].lower()
    msg = FakeMessage("Wrong account number", user_id=999001)
    msg.bot = bot
    await admin_h.msg_admin_withdrawal_reject_reason(
        msg, session_factory=session_factory, state=fake_state)
    assert fake_state.state is None
    async with session_factory() as s:
        from app.models import WithdrawalRequest  # noqa: PLC0415

        wd = await s.get(WithdrawalRequest, wd_id)
        assert wd.status == "rejected"
        assert wd.review_note == "Wrong account number"
    assert any("Wrong account number" in text for _, text in bot.sent)


async def test_bot_withdrawal_reject_no_reason_path(session_factory, fake_state):
    """'⏭️ No reason' still rejects in one tap, with an empty note."""
    from app.bot.handlers import admin as admin_h  # noqa: PLC0415

    async with session_factory() as s:
        await admin_svc.ensure_roles_exist(s)
        await admin_svc.bootstrap_super_admin(s, 999001)
    wd_id = await _pending_withdrawal(session_factory, user_tid=787)
    bot = _FakeBot()
    cb = FakeCallback(f"admin:wd:reject_noreason:{wd_id}", user_id=999001, bot=bot)
    await admin_h.cb_admin_withdrawal_reject_noreason(
        cb, lang="en", session_factory=session_factory, state=fake_state)
    async with session_factory() as s:
        from app.models import WithdrawalRequest  # noqa: PLC0415

        wd = await s.get(WithdrawalRequest, wd_id)
        assert wd.status == "rejected"
        assert not wd.review_note


# ---------------------------------------------------------------- Bug 8: talk-to-admin wording

def test_contact_admin_wording_is_the_promised_one():
    """Guided-buy spec promised '💬 Admin-এর সাথে কথা বলো' — the live
    button read '💬 অ্যাডমিনের সাথে যোগাযোগ' instead."""
    from app.i18n import t  # noqa: PLC0415

    assert t("contact_admin", "en") == "💬 Talk to Admin"
    assert t("contact_admin", "bn") == "💬 Admin-এর সাথে কথা বলো"
    from app.bot.keyboards import buy_help_keyboard  # noqa: PLC0415

    kb = buy_help_keyboard("bn", "package")
    assert any("💬 Admin-এর সাথে কথা বলো" in b.text
               for row in kb.inline_keyboard for b in row)


# ---------------------------------------------------------------- Bug 9: FA list actions

async def test_free_accounts_list_actions_pending_vs_rejected(web_env):
    """'—' on all 3 (rejected) rows is correct — processed requests need
    no actions. But PENDING rows must show Approve/Reject.

    Audit fix (4 Dec 2026): Approve only shows once the admin has
    marked 'Logged out' — before that the button errored, so a pending
    request that is NOT logged out shows Reject only."""
    client, factory, _ = web_env
    async with factory() as s:
        user_a = await make_user(s, telegram_id=788, username="faactions")
        user_b = await make_user(s, telegram_id=789, username="fadone")
        user_c = await make_user(s, telegram_id=790, username="fanologout")
        pending = await free_acct_svc.create_request(
            s, user_a, None, "pending@example.com", "secret123")
        await free_acct_svc.mark_logged_out(s, pending.id, 999001)
        not_logged_out = await free_acct_svc.create_request(
            s, user_c, None, "waiting@example.com", "secret789")
        done = await free_acct_svc.create_request(
            s, user_b, None, "done@example.com", "secret456")
        await free_acct_svc.reject_request(s, done.id, 999001)
        await s.commit()
        pid, nid, did = pending.id, not_logged_out.id, done.id
    page = client.get("/free-accounts")
    assert page.status_code == 200
    text = page.text
    assert f"/free-accounts/{pid}/approve" in text
    assert f"/free-accounts/{pid}/reject" in text
    assert f"/free-accounts/{nid}/approve" not in text
    assert f"/free-accounts/{nid}/reject" in text
    assert f"/free-accounts/{did}/approve" not in text
    assert f"/free-accounts/{did}/reject" not in text
