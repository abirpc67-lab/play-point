"""Payment screenshots + full mobile dashboard (owner order 30 Nov 22:28).

Covers: the proof helpers, the ensure-columns migration on an old-schema
DB, grant_role creating a missing user, the buy/deposit screenshot state
machines, and the web dashboard (proof display, /proofs route, product-add
with prices, roles grant, POST error handling, every main page loads).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.testclient import TestClient

from app.bot.handlers.buy import BuyStates
from app.bot.handlers.wallet import DepositStates
from app.config import Settings
from app.database import Base, ensure_payment_proof_columns
from app.models import Admin, DepositRequest, Order, Product, User
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import proofs as proofs_svc
from app.services import wallet as wallet_svc
from tests.conftest import make_buy_product, make_method, make_user
from tests.test_bot_handlers import FakeMessage, fake_state  # noqa: F401  (fixture reuse)


class FakeBotMedia:
    """Bot double: download() writes fake jpeg bytes; send_* record calls."""

    def __init__(self):
        self.sent_messages: list = []
        self.sent_photos: list = []

    async def download(self, file, destination):
        destination.write_bytes(b"fake-jpeg-bytes")

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent_messages.append((chat_id, text, reply_markup))

    async def send_photo(self, chat_id, photo, caption=None, reply_markup=None):
        self.sent_photos.append((chat_id, photo, caption, reply_markup))


def _fake_photo(file_unique_id="uniq1"):
    return SimpleNamespace(
        file_id="p1", file_unique_id=file_unique_id,
        file_size=100, width=10, height=10,
    )


# ---------------------------------------------------------------- proof helpers

def test_proof_filename_guards():
    assert proofs_svc.is_proof_filename("order_12.jpg") is True
    assert proofs_svc.is_proof_filename("deposit_7.png") is True
    assert proofs_svc.is_proof_filename("tmp_abc-1.jpg") is True
    assert proofs_svc.is_proof_filename("../etc/passwd") is False
    assert proofs_svc.is_proof_filename("order_12.exe") is False
    assert proofs_svc.is_proof_filename("foo.jpg") is False
    assert proofs_svc.is_proof_filename("order_12.jpg ") is False
    assert proofs_svc.is_proof_filename("") is False


def test_tmp_filename_sanitizes():
    assert proofs_svc.tmp_proof_filename("abc/def!") == "tmp_abcdef.jpg"
    assert proofs_svc.proof_filename("order", 12) == "order_12.jpg"
    assert proofs_svc.proof_filename("deposit", 7) == "deposit_7.jpg"


def test_finalize_and_discard(tmp_path):
    tmp = tmp_path / "tmp_x.jpg"
    tmp.write_bytes(b"x")
    assert proofs_svc.finalize_proof(tmp, "order", 12) == "order_12.jpg"
    assert (tmp_path / "order_12.jpg").is_file()
    assert not tmp.exists()
    proofs_svc.discard_proof(tmp_path / "does-not-exist.jpg")  # no raise


def test_pick_photo_prefers_photo_then_image_document():
    msg = FakeMessage()
    assert proofs_svc.pick_photo(msg) is None
    msg.photo = [_fake_photo("a"), _fake_photo("b")]
    assert proofs_svc.pick_photo(msg).file_unique_id == "b"
    msg2 = FakeMessage()
    msg2.document = SimpleNamespace(mime_type="image/png", file_unique_id="d1")
    assert proofs_svc.pick_photo(msg2).file_unique_id == "d1"
    msg3 = FakeMessage()
    msg3.document = SimpleNamespace(mime_type="application/pdf", file_unique_id="d2")
    assert proofs_svc.pick_photo(msg3) is None


# ---------------------------------------------------------------- schema ensure

async def test_ensure_payment_proof_columns_adds_to_old_db(engine):
    """A DB built before migration 0006 has no proof columns; the startup
    ensure must add them (this is what the Render DB needs)."""
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE orders DROP COLUMN payment_proof_path"))
        await conn.execute(text("ALTER TABLE deposit_requests DROP COLUMN payment_proof_path"))
    await ensure_payment_proof_columns(engine)
    async with engine.begin() as conn:
        order_cols = [r[1] for r in (await conn.execute(text("PRAGMA table_info(orders)"))).all()]
        dep_cols = [r[1] for r in (await conn.execute(text("PRAGMA table_info(deposit_requests)"))).all()]
    assert "payment_proof_path" in order_cols
    assert "payment_proof_path" in dep_cols
    # Second run is a no-op (idempotent).
    await ensure_payment_proof_columns(engine)


# ---------------------------------------------------------------- services

async def test_grant_role_creates_missing_user(session):
    await admin_svc.ensure_roles_exist(session)
    await admin_svc.grant_role(session, 777001, "order_manager", granted_by=999001)
    assert await admin_svc.is_admin(session, 777001) is True
    assert await admin_svc.has_permission(session, 777001, "orders.approve") is True
    assert await admin_svc.has_permission(session, 777001, "finance.approve") is False
    user = (await session.execute(
        select(User).where(User.telegram_id == 777001)
    )).scalars().first()
    assert user is not None and user.status == "active"
    admin = (await session.execute(select(Admin).where(Admin.user_id == user.id))).scalars().first()
    assert admin is not None and admin.added_by == 999001


async def test_create_buy_order_and_deposit_store_proof_path(session):
    product = await make_buy_product(session)
    method = await make_method(session)
    user = await make_user(session, telegram_id=661)
    order = await orders_svc.create_buy_order(
        session, user, product.id, 1, method.id, "AB12CD34",
        payment_proof_path="order_9.jpg",
    )
    assert order.payment_proof_path == "order_9.jpg"
    deposit = await payments_svc.create_deposit_request(
        session, user, method.id, "500", "76EDB575",
        payment_proof_path="deposit_3.jpg",
    )
    assert deposit.payment_proof_path == "deposit_3.jpg"


# ---------------------------------------------------------------- buy screenshot flow

async def test_buy_reference_asks_for_screenshot(session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    msg = FakeMessage(text="AB12CD34EF", user_id=662)
    await buy_h.buy_reference(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.screenshot
    assert "screenshot" in msg.sent[-1][0].lower()


async def test_buy_screenshot_text_reprompts(session, session_factory, fake_state, tmp_path, monkeypatch):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    product = await make_buy_product(session)
    method = await make_method(session)
    fake_state.data = {
        "product_id": str(product.id), "quantity": "1",
        "unit_price": "10.00", "method_id": str(method.id), "reference": "AB12CD34EF",
    }
    fake_state.state = BuyStates.screenshot
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    msg = FakeMessage(text="here is my screenshot", user_id=662)
    await buy_h.buy_screenshot(msg, lang="en", state=fake_state)
    assert "screenshot" in msg.sent[-1][0].lower()
    assert "proof_tmp" not in fake_state.data
    assert list(tmp_path.iterdir()) == []


async def test_buy_screenshot_photo_downloads_tmp(session, session_factory, fake_state, tmp_path, monkeypatch):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    product = await make_buy_product(session)
    method = await make_method(session)
    fake_state.data = {
        "product_id": str(product.id), "quantity": "2",
        "unit_price": "10.00", "method_id": str(method.id), "reference": "AB12CD34EF",
    }
    fake_state.state = BuyStates.screenshot
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    msg = FakeMessage(user_id=662)
    msg.photo = [_fake_photo("uniq1")]
    msg.bot = FakeBotMedia()
    await buy_h.buy_screenshot(msg, lang="en", state=fake_state)
    tmp_proof = tmp_path / "tmp_uniq1.jpg"
    assert fake_state.data["proof_tmp"] == str(tmp_proof)
    assert tmp_proof.is_file()
    assert "summary" in msg.sent[-1][0].lower() or "total" in msg.sent[-1][0].lower()


# ---------------------------------------------------------------- deposit screenshot flow

async def test_deposit_reference_asks_for_screenshot(session, session_factory, fake_state):
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    method = await make_method(session)
    fake_state.data = {"method_id": str(method.id), "amount": "500"}
    msg = FakeMessage(text="76EDB575", user_id=663)
    await wallet_h.deposit_reference(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == DepositStates.screenshot
    assert "screenshot" in msg.sent[-1][0].lower()


async def test_deposit_screenshot_text_reprompts_no_deposit(session, session_factory, fake_state, tmp_path, monkeypatch):
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    method = await make_method(session)
    user = await make_user(session, telegram_id=663)
    fake_state.data = {"method_id": str(method.id), "amount": "500", "reference": "76EDB575"}
    fake_state.state = DepositStates.screenshot
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    msg = FakeMessage(text="my payment proof", user_id=663)
    msg.bot = FakeBotMedia()
    await wallet_h.deposit_screenshot(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "screenshot" in msg.sent[-1][0].lower()
    rows = (await session.execute(select(DepositRequest))).scalars().all()
    assert rows == []


async def test_deposit_screenshot_photo_creates_deposit_with_proof_and_admin_dm(
    session, session_factory, fake_state, tmp_path, monkeypatch,
):
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    method = await make_method(session)
    user = await make_user(session, telegram_id=663, username="depositor1")
    fake_state.data = {"method_id": str(method.id), "amount": "500", "reference": "76EDB575"}
    fake_state.state = DepositStates.screenshot
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    bot = FakeBotMedia()
    msg = FakeMessage(user_id=663)
    msg.photo = [_fake_photo("uniq9")]
    msg.bot = bot
    await wallet_h.deposit_screenshot(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    dep = (await session.execute(select(DepositRequest))).scalars().first()
    assert dep is not None
    assert dep.payment_proof_path == f"deposit_{dep.id}.jpg"
    assert (tmp_path / f"deposit_{dep.id}.jpg").is_file()
    assert not (tmp_path / "tmp_uniq9.jpg").exists()
    assert dep.status == "pending"
    # The buyer got the deposit-created reply.
    assert any("deposit" in text.lower() for text, _ in msg.sent)
    # The admin DM went out WITH the screenshot photo attached.
    assert bot.sent_photos, "admin was not DM'd with the photo"
    chat_id, photo, caption, markup = bot.sent_photos[0]
    assert "New deposit request" in caption
    assert "76EDB575" in caption
    assert "500" in caption
    buttons = [b for row in markup.inline_keyboard for b in row]
    assert any(b.callback_data and b.callback_data.startswith("admin:dep:approve:") for b in buttons)


# ---------------------------------------------------------------- web dashboard

@pytest_asyncio.fixture
async def web_env(tmp_path, monkeypatch):
    """A real file DB + TestClient logged in as super admin 999001."""
    from app.web.admin_app import create_admin_app  # noqa: PLC0415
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
    # Proofs live in tmp_path for these tests.
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    yield client, factory, tmp_path
    await eng.dispose()


MAIN_PAGES = [
    "/", "/users", "/orders", "/orders/buy", "/orders/sell", "/orders/quick-sell",
    "/deposits", "/withdrawals", "/payment-methods", "/products", "/pricing",
    "/wallet", "/transactions", "/cancellations", "/announcements", "/support",
    "/roles", "/notifications", "/security-logs", "/system", "/reports", "/backup",
]


async def test_web_all_main_pages_load_200(web_env):
    client, _, _ = web_env
    for page in MAIN_PAGES:
        resp = client.get(page)
        assert resp.status_code == 200, f"{page} -> {resp.status_code}"


async def test_web_login_required_without_session(web_env):
    _, factory, _ = web_env
    from app.web.admin_app import create_admin_app  # noqa: PLC0415
    anon = TestClient(create_admin_app(factory, Settings()))
    resp = anon.get("/orders", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


async def test_web_roles_grant_creates_missing_user(web_env):
    client, factory, _ = web_env
    resp = client.post(
        "/roles/grant", data={"telegram_id": "777001", "role": "order_manager"},
        follow_redirects=False,
    )
    assert resp.status_code == 303, resp.text
    async with factory() as s:
        assert await admin_svc.is_admin(s, 777001) is True
        assert await admin_svc.has_permission(s, 777001, "orders.approve") is True
    # The roles page now lists the new admin.
    page = client.get("/roles")
    assert page.status_code == 200
    assert "777001" in page.text


async def test_web_roles_grant_unknown_role_shows_error_not_500(web_env):
    client, _, _ = web_env
    resp = client.post(
        "/roles/grant", data={"telegram_id": "777002", "role": "wizard"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "unknown role" in resp.text.lower()
    assert "error-banner" in resp.text


async def test_web_products_add_with_prices_in_one_step(web_env):
    client, factory, _ = web_env
    resp = client.post(
        "/products/add",
        data={"name": "Web Pack", "kind": "buy", "buy_price": "250", "sell_rate": "300"},
        follow_redirects=False,
    )
    assert resp.status_code == 303, resp.text
    async with factory() as s:
        from app.services import products as products_svc  # noqa: PLC0415
        product = (await s.execute(
            select(Product).where(Product.name == "Web Pack")
        )).scalars().first()
        assert product is not None
        price = await products_svc.get_active_price(s, product.id)
        assert price is not None
        from decimal import Decimal  # noqa: PLC0415
        assert price.buy_price == Decimal("250.00")
        assert price.sell_rate == Decimal("300.00")


async def test_web_products_add_bad_price_shows_error_and_creates_nothing(web_env):
    client, factory, _ = web_env
    resp = client.post(
        "/products/add",
        data={"name": "Bad Pack", "kind": "buy", "buy_price": "abc"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "error-banner" in resp.text
    async with factory() as s:
        from app.models import Product  # noqa: PLC0415
        rows = (await s.execute(select(Product).where(Product.name == "Bad Pack"))).scalars().all()
        assert rows == []


async def test_web_pricing_add_bad_product_id_shows_error(web_env):
    client, _, _ = web_env
    resp = client.post(
        "/pricing/add",
        data={"product_id": "abc", "buy_price": "10"},
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert "error-banner" in resp.text
    assert "must be a number" in resp.text


async def test_web_proof_display_and_route(web_env):
    client, factory, tmp_path = web_env
    async with factory() as s:
        product = await make_buy_product(s)
        method = await make_method(s)
        user = await make_user(s, telegram_id=664)
        order = await orders_svc.create_buy_order(
            s, user, product.id, 1, method.id, "AB12CD34",
        )
        deposit = await payments_svc.create_deposit_request(
            s, user, method.id, "500", "76EDB575",
        )
        order.payment_proof_path = f"order_{order.id}.jpg"
        deposit.payment_proof_path = f"deposit_{deposit.id}.jpg"
        await s.commit()
    order_proof = f"order_{order.id}.jpg"
    dep_proof = f"deposit_{deposit.id}.jpg"
    (tmp_path / order_proof).write_bytes(b"fake-jpeg")
    (tmp_path / dep_proof).write_bytes(b"fake-jpeg")
    # Detail pages show the screenshot image.
    order_page = client.get(f"/orders/{order.id}")
    assert order_page.status_code == 200
    assert f"/proofs/{order_proof}" in order_page.text
    assert "proof-img" in order_page.text
    dep_page = client.get(f"/deposits/{deposit.id}")
    assert dep_page.status_code == 200
    assert f"/proofs/{dep_proof}" in dep_page.text
    # List pages show the proof badge.
    orders_page = client.get("/orders")
    assert "📷 yes" in orders_page.text
    # The proof route serves the file, and rejects traversal / bad names.
    assert client.get(f"/proofs/{order_proof}").status_code == 200
    assert client.get(f"/proofs/{dep_proof}").status_code == 200
    assert client.get("/proofs/missing.jpg").status_code == 404
    assert client.get("/proofs/%2e%2e%2fetc%2fpasswd").status_code in (400, 404)
    assert client.get("/proofs/order_1.exe").status_code == 404


async def test_web_approve_after_reject_shows_error_not_500(web_env):
    client, factory, _ = web_env
    async with factory() as s:
        product = await make_buy_product(s)
        method = await make_method(s)
        user = await make_user(s, telegram_id=665)
        order = await orders_svc.create_buy_order(
            s, user, product.id, 1, method.id, "AB12CD34",
        )
    first = client.post(f"/orders/{order.id}/reject", follow_redirects=False)
    assert first.status_code == 303
    # "rejected" is terminal: approving it now must re-render the detail
    # page with a clear error, not a 500.
    second = client.post(f"/orders/{order.id}/approve", follow_redirects=False)
    assert second.status_code == 200
    assert "error-banner" in second.text
    assert "already rejected" in second.text


async def test_web_orders_list_links_and_detail_by_id_or_number(web_env):
    """30 Nov 22:48 live defect: /orders list links + detail page must be
    reachable. The Order ID links to /orders/{id}, a View button links to
    the same URL, and the detail page opens by numeric id AND by order
    number (PP-...), showing the proof image and Approve/Reject."""
    client, factory, tmp_path = web_env
    async with factory() as s:
        product = await make_buy_product(s)
        method = await make_method(s)
        user = await make_user(s, telegram_id=666)
        order = await orders_svc.create_buy_order(
            s, user, product.id, 1, method.id, "AB12CD34",
        )
        order.payment_proof_path = f"order_{order.id}.jpg"
        await s.commit()
    (tmp_path / f"order_{order.id}.jpg").write_bytes(b"fake-jpeg")
    page = client.get("/orders")
    assert page.status_code == 200
    assert f'<a href="/orders/{order.id}">{order.order_number}</a>' in page.text
    assert f'<a class="btn" href="/orders/{order.id}">View</a>' in page.text
    assert "javascript:void(0)" not in page.text
    # Buy / sell / quick-sell lists carry the same View button.
    assert '<a class="btn" href="/orders/' in client.get("/orders/buy").text
    # Detail reachable by numeric id and by order number.
    for ident in (str(order.id), order.order_number):
        detail = client.get(f"/orders/{ident}")
        assert detail.status_code == 200, ident
        assert order.order_number in detail.text
        assert "Approve" in detail.text and "Reject" in detail.text
        assert "proof-img" in detail.text
        assert f"/proofs/order_{order.id}.jpg" in detail.text
    # Approve by order number also works (redirect carries a success msg).
    resp = client.post(f"/orders/{order.order_number}/approve", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/orders/{order.id}?msg=")
    assert "success-banner" in client.get(resp.headers["location"]).text


async def test_web_missing_order_renders_html_404_not_json(web_env):
    """A missing order id must render the dashboard list page with an
    error banner (404), not raw JSON {"detail": "order not found"}."""
    client, _, _ = web_env
    for bad in ("99999", "PP-20261130-000000"):
        resp = client.get(f"/orders/{bad}")
        assert resp.status_code == 404, bad
        assert "application/json" not in resp.headers.get("content-type", "")
        assert "not found" in resp.text.lower()
        assert "error-banner" in resp.text
        assert "/orders" in resp.text
    resp = client.post("/orders/99999/approve", follow_redirects=False)
    assert resp.status_code == 404
    assert "error-banner" in resp.text


async def test_web_list_actions_approve_reject_from_lists(web_env):
    """List-page Approve/Reject: buttons on /orders, /deposits,
    /withdrawals, /cancellations + home attention; POST with next= stays
    on the list with a success banner; unsafe next falls back to detail."""
    client, factory, tmp_path = web_env
    async with factory() as s:
        product = await make_buy_product(s)
        method = await make_method(s)
        user = await make_user(s, telegram_id=667)
        order = await orders_svc.create_buy_order(s, user, product.id, 1, method.id, "AB12CD34")
        order.payment_proof_path = f"order_{order.id}.jpg"
        order2 = await orders_svc.create_buy_order(s, user, product.id, 2, method.id, "CD34EF56")
        order3 = await orders_svc.create_buy_order(s, user, product.id, 3, method.id, "EF56GH78")
        order4 = await orders_svc.create_buy_order(s, user, product.id, 4, method.id, "GH78IJ90")
        dep = await payments_svc.create_deposit_request(s, user, method.id, "500", "76EDB575")
        dep.payment_proof_path = f"deposit_{dep.id}.jpg"
        # Fund the user so a withdrawal request can be created.
        fund = await payments_svc.create_deposit_request(s, user, method.id, "200", "ZZ11YY22")
        await wallet_svc.approve_deposit(s, fund.id, 999001)
        wd = await payments_svc.create_withdrawal_request(s, user, method.id, "80", "01712345678")
        req = await orders_svc.request_cancellation(s, user, order2.id, "changed my mind")
        await s.commit()
    (tmp_path / f"order_{order.id}.jpg").write_bytes(b"fake-jpeg")
    (tmp_path / f"deposit_{dep.id}.jpg").write_bytes(b"fake-jpeg")

    # Lists show Approve/Reject forms for pending items only.
    orders_page = client.get("/orders")
    assert f'action="/orders/{order.id}/approve"' in orders_page.text
    assert f'action="/orders/{order.id}/reject"' in orders_page.text
    assert 'name="next" value="/orders"' in orders_page.text
    assert f'action="/orders/{order2.id}/approve"' not in orders_page.text  # cancellation_requested
    assert f'action="/deposits/{dep.id}/approve"' in client.get("/deposits").text
    assert f'action="/withdrawals/{wd.id}/approve"' in client.get("/withdrawals").text
    assert f'action="/cancellations/{req.id}/approve"' in client.get("/cancellations").text
    # Home attention section lists them with proof thumbnails + revenue.
    home = client.get("/")
    assert "Pending attention" in home.text
    assert order.order_number in home.text
    assert f"/proofs/order_{order.id}.jpg" in home.text
    assert f"/proofs/deposit_{dep.id}.jpg" in home.text
    assert "Revenue" in home.text
    assert "Today — revenue" in home.text

    # Approve the order from the list: stays on the list with a banner.
    resp = client.post(f"/orders/{order.id}/approve", data={"next": "/orders"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/orders?msg=")
    page = client.get(resp.headers["location"])
    assert "success-banner" in page.text
    assert "approved" in page.text.lower()
    assert f'action="/orders/{order.id}/approve"' not in page.text  # no longer pending
    # Reject the deposit from its list.
    resp = client.post(f"/deposits/{dep.id}/reject", data={"next": "/deposits"}, follow_redirects=False)
    assert resp.status_code == 303
    assert "success-banner" in client.get(resp.headers["location"]).text
    # Approve the withdrawal + cancellation from their lists.
    for url, next_url in ((f"/withdrawals/{wd.id}/approve", "/withdrawals"),
                          (f"/cancellations/{req.id}/approve", "/cancellations")):
        resp = client.post(url, data={"next": next_url}, follow_redirects=False)
        assert resp.status_code == 303, url
        assert "success-banner" in client.get(resp.headers["location"]).text
    # Approve is idempotent: approving an already-approved order succeeds again.
    resp = client.post(f"/orders/{order.id}/approve", data={"next": "/orders"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/orders?msg=")
    # Reject-then-approve is a real error: rejected is terminal.
    resp = client.post(f"/orders/{order3.id}/reject", data={"next": "/orders"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/orders?msg=")
    resp = client.post(f"/orders/{order3.id}/approve", data={"next": "/orders"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/orders?error=")
    assert "error-banner" in client.get(resp.headers["location"]).text
    # Unsafe next falls back to the detail page, never an external URL.
    resp = client.post(f"/orders/{order4.id}/approve", data={"next": "https://evil.example/x"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/orders/{order4.id}")
    assert "evil.example" not in resp.headers["location"]


async def test_web_detail_copy_buttons(web_env):
    """Detail pages carry copy buttons for TrxID/reference + Telegram ID."""
    client, factory, _ = web_env
    async with factory() as s:
        product = await make_buy_product(s)
        method = await make_method(s)
        user = await make_user(s, telegram_id=669, username="copyuser")
        order = await orders_svc.create_buy_order(s, user, product.id, 1, method.id, "AB12CD34")
        dep = await payments_svc.create_deposit_request(s, user, method.id, "500", "76EDB575")
        await s.commit()
    assert 'class="copy-btn" data-copy="AB12CD34"' in client.get(f"/orders/{order.id}").text
    assert 'class="copy-btn" data-copy="76EDB575"' in client.get(f"/deposits/{dep.id}").text
    assert 'class="copy-btn" data-copy="669"' in client.get(f"/users/{user.id}").text


class _FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))


class _FailingBot:
    async def send_message(self, chat_id, text):
        raise RuntimeError("telegram down")


async def _web_client_with_bot(tmp_path, bot):
    """Logged-in TestClient whose app was given a (fake) bot."""
    from app.web.admin_app import create_admin_app  # noqa: PLC0415
    db_path = tmp_path / "webbot.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(eng, expire_on_commit=False)
    async with factory() as s:
        await admin_svc.ensure_roles_exist(s)
        await admin_svc.bootstrap_super_admin(s, 999001)
    app = create_admin_app(factory, Settings(), bot=bot)
    client = TestClient(app)
    resp = client.post("/login", data={"telegram_id": "999001"}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    return client, factory, eng


async def test_web_notify_user_on_approve_with_bot(tmp_path):
    """Web approve notifies the user on Telegram, like /admin does — and
    auto-posts the payment proof to the Payment Proof group."""
    fake = _FakeBot()
    client, factory, eng = await _web_client_with_bot(tmp_path, fake)
    try:
        async with factory() as s:
            product = await make_buy_product(s)
            method = await make_method(s)
            user = await make_user(s, telegram_id=668)
            order = await orders_svc.create_buy_order(s, user, product.id, 1, method.id, "AB12CD34")
            dep = await payments_svc.create_deposit_request(s, user, method.id, "500", "76EDB575")
            await s.commit()
        resp = client.post(f"/orders/{order.id}/approve", follow_redirects=False)
        assert resp.status_code == 303
        resp = client.post(f"/deposits/{dep.id}/reject", follow_redirects=False)
        assert resp.status_code == 303
        assert len(fake.sent) == 3
        assert fake.sent[0] == (668, f"✅ Your order {order.order_number} was approved!")
        group_chat, group_text = fake.sent[1]
        assert group_chat == -1006095775950
        assert group_text.startswith(
            "🎉 New Purchase\n────────────────\n👤 Buyer : T••• (668••••••)")
        assert "🛍️ Product : 100 Points" in group_text
        assert "📊 Qty : 1" in group_text
        assert "💰 Total : 10.00 BDT" in group_text
        assert "🔢 TrxID : AB12CD34" in group_text
        assert f"🆔 Ref ID : {order.order_number}" in group_text
        assert fake.sent[2] == (668, "❌ Your deposit request was rejected.")
    finally:
        await eng.dispose()


async def test_web_notify_failure_never_breaks_action(tmp_path):
    """A failing Telegram send must not break the admin action."""
    client, factory, eng = await _web_client_with_bot(tmp_path, _FailingBot())
    try:
        async with factory() as s:
            product = await make_buy_product(s)
            method = await make_method(s)
            user = await make_user(s, telegram_id=670)
            order = await orders_svc.create_buy_order(s, user, product.id, 1, method.id, "AB12CD34")
            await s.commit()
        resp = client.post(f"/orders/{order.id}/approve", follow_redirects=False)
        assert resp.status_code == 303
        async with factory() as s:
            saved = await orders_svc.get_order(s, order.id)
            assert saved.status == "approved"
    finally:
        await eng.dispose()
