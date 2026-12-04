"""Guided buy for new/confused users (owner order 2 Dec 2026).

Covers: the first-time 3-step guide (shown once, then skipped),
tap-to-pick quantity buttons (within min/max, typing still works),
the Google-email step for Play Points Accounts (never asked before),
the 🆘 help button on every buy step with a talk-to-admin button,
step numbers + one-line explanations, and the buyer email stored on
the order + shown to the admin.
"""
from __future__ import annotations

from sqlalchemy import select, text

from app.bot.handlers.buy import BuyStates
from app.database import ensure_guided_buy_columns
from app.models import Category, Order
from app.services import products as products_svc
from app.services import users as users_svc
from tests.conftest import make_buy_product, make_method, make_user
from tests.test_bot_handlers import FakeCallback, FakeMessage, fake_state  # noqa: F401  (fixture reuse)
from tests.test_payment_proofs import FakeBotMedia, _fake_photo


async def _accounts_product(session, min_qty="1", max_qty="10"):
    """A Play Points Account product (the category that needs email)."""
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    product = await products_svc.create_product(
        session, "🇺🇸 USA Play Points Account", "buy", category_id=cat.id)
    await products_svc.set_price(
        session, product.id, buy_price="50.00", min_qty=min_qty, max_qty=max_qty)
    return cat, product


def _button_labels(keyboard):
    return [b.text for row in keyboard.inline_keyboard for b in row]


def _button_callbacks(keyboard):
    return [b.callback_data for row in keyboard.inline_keyboard for b in row
            if b.callback_data]


async def test_buy_menu_shows_guide_first_time(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 701, "newbie", "Newbie")
    cb = FakeCallback("menu:buy", user_id=701)
    await buy_h.cb_buy_menu(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert cb.message.edited, "guide should replace the menu message"
    text = cb.message.edited[0][0]
    assert "a few easy steps" in text or "৩ সহজ ধাপে" in text
    assert "TrxID" in text
    labels = _button_labels(cb.message.edited[0][1])
    assert any("Got it" in label for label in labels)
    assert any("Talk to Admin" in label for label in labels)
    # Flag is NOT set yet — the user only saw the guide.
    refreshed = await users_svc.get_user_by_telegram(session, 701)
    await session.refresh(refreshed)
    assert refreshed.buy_guide_seen is False


async def test_buy_menu_skips_guide_after_got_it(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 702, "newbie2", "Newbie2")
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    # First tap: guide. Tap Got it: categories + flag set.
    cb = FakeCallback("menu:buy", user_id=702)
    await buy_h.cb_buy_menu(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert "a few easy steps" in cb.message.edited[0][0]
    cb2 = FakeCallback("buy:guide:ok", user_id=702)
    await buy_h.cb_buy_guide_ok(cb2, lang="en", session_factory=session_factory, state=fake_state)
    assert "Choose what to buy" in cb2.message.edited[0][0]
    refreshed = await users_svc.get_user_by_telegram(session, 702)
    await session.refresh(refreshed)
    assert refreshed.buy_guide_seen is True
    # Second Buy tap: straight to categories, no guide.
    cb3 = FakeCallback("menu:buy", user_id=702)
    await buy_h.cb_buy_menu(cb3, lang="en", session_factory=session_factory, state=fake_state)
    assert "Choose what to buy" in cb3.message.edited[0][0]
    assert "3 easy steps" not in cb3.message.edited[0][0]


async def test_buy_category_shows_step_number_and_help(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 703, "buyer3", "Buyer3")
    cat, product = await _accounts_product(session)
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=703)
    await buy_h.cb_buy_category(cb, lang="en", session_factory=session_factory, state=fake_state)
    text = cb.message.edited[0][0]
    assert "Step 1/8" in text
    assert "নিজের mail লাগবে" in text or "own email" in text
    labels = _button_labels(cb.message.edited[0][1])
    assert any("Need help" in label for label in labels)


async def test_buy_package_shows_quantity_buttons_in_range(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 704, "buyer4", "Buyer4")
    cat, product = await _accounts_product(session)
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=704)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert fake_state.state == BuyStates.quantity
    text = cb.message.edited[0][0]
    assert "Step 2/8" in text
    callbacks = _button_callbacks(cb.message.edited[0][1])
    assert "buy:qty:1" in callbacks
    assert "buy:qty:2" in callbacks
    assert "buy:qty:3" in callbacks
    assert "buy:qty:5" in callbacks
    assert "buy:qty:10" in callbacks


async def test_buy_package_quantity_buttons_respect_min_max(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 705, "buyer5", "Buyer5")
    cat, product = await _accounts_product(session, min_qty="5", max_qty="5")
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=705)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    callbacks = _button_callbacks(cb.message.edited[0][1])
    assert callbacks.count("buy:qty:5") == 1
    assert "buy:qty:1" not in callbacks
    assert "buy:qty:10" not in callbacks


async def test_buy_quantity_button_goes_to_email_for_accounts(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 706, "buyer6", "Buyer6")
    cat, product = await _accounts_product(session)
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=706)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb2 = FakeCallback("buy:qty:2", user_id=706)
    await buy_h.cb_buy_quantity(
        cb2, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.email
    assert fake_state.data["quantity"] == "2"
    text = cb2.message.edited[0][0]
    assert "Step 3/8" in text
    assert "email" in text.lower()


async def test_buy_quantity_button_goes_to_method_for_other_categories(
    session, session_factory, fake_state,
):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 707, "buyer7", "Buyer7")
    product = await make_buy_product(session)
    method = await make_method(session)
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=707)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb2 = FakeCallback("buy:qty:3", user_id=707)
    await buy_h.cb_buy_quantity(
        cb2, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.method
    text = cb2.message.edited[0][0]
    assert "Step 3/6" in text  # no email step for non-account products
    assert "Total" in text


async def test_buy_quantity_button_out_of_range_refused(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 708, "buyer8", "Buyer8")
    cat, product = await _accounts_product(session, min_qty="5", max_qty="5")
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=708)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb2 = FakeCallback("buy:qty:1", user_id=708)
    await buy_h.cb_buy_quantity(
        cb2, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.quantity  # stayed put
    assert cb2.answered and "Invalid quantity" in (cb2.answered[0][0] or "")


async def test_buy_email_invalid_reprompts(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 709, "buyer9", "Buyer9")
    fake_state.state = BuyStates.email
    msg = FakeMessage(text="not-an-email", user_id=709)
    await buy_h.buy_email(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.email
    assert "email" in msg.sent[-1][0].lower()
    assert "buyer_email" not in fake_state.data


async def test_buy_email_valid_goes_to_password(session, session_factory, fake_state):
    """Urgent fix (owner order 3 Dec 2026, ~21:12): after the email the
    accounts flow asks for the Google account password — the admin
    could never log in without it."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 710, "buyer10", "Buyer10")
    method = await make_method(session)
    fake_state.data = {
        "product_id": "1", "quantity": "2", "unit_price": "50.00",
        "min_qty": "1", "max_qty": "10", "is_accounts": True,
    }
    fake_state.state = BuyStates.email
    msg = FakeMessage(text="buyer@gmail.com", user_id=710)
    await buy_h.buy_email(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.password
    assert fake_state.data["buyer_email"] == "buyer@gmail.com"
    assert "Step 4/8" in msg.sent[-1][0]
    assert "password" in msg.sent[-1][0].lower()


async def test_buy_password_empty_reprompts(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 714, "buyer14", "Buyer14")
    fake_state.state = BuyStates.password
    msg = FakeMessage(text="   ", user_id=714)
    await buy_h.buy_password(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.password
    assert "buyer_password" not in fake_state.data
    assert not msg.deleted


async def test_buy_password_valid_deletes_message_and_goes_to_method(
    session, session_factory, fake_state,
):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 715, "buyer15", "Buyer15")
    method = await make_method(session)
    fake_state.data = {
        "product_id": "1", "quantity": "2", "unit_price": "50.00",
        "min_qty": "1", "max_qty": "10", "is_accounts": True,
        "buyer_email": "buyer@gmail.com",
    }
    fake_state.state = BuyStates.password
    msg = FakeMessage(text="s3cret-pass", user_id=715)
    await buy_h.buy_password(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert msg.deleted, "the password message must be deleted from the chat"
    assert fake_state.data["buyer_password"] == "s3cret-pass"
    assert fake_state.state == BuyStates.method
    assert "Step 5/8" in msg.sent[-1][0]


def test_trxid_help_example_is_not_a_real_trxid():
    """The help text used to show AB12CD34EF as the example — a REAL
    previously-used TrxID (test Deposit #3), so customers copied it
    and hit the duplicate-TrxID warning. The example is now
    XXXXXXXXXX, which can never pass the validator (no digit)."""
    from app.i18n import t  # noqa: PLC0415
    for lang in ("en", "bn"):
        text = t("buy_help_reference", lang)
        assert "AB12CD34EF" not in text
        assert "XXXXXXXXXX" in text


async def test_buy_help_button_shows_help_and_admin_contact(session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    cb = FakeCallback("buy:help:reference", user_id=711)
    await buy_h.cb_buy_help(cb, lang="en")
    assert cb.message.sent, "help text should be sent as a new message"
    text = cb.message.sent[0][0]
    assert "TrxID" in text
    assert "Transaction History" in text
    assert "admin" in text.lower()
    keyboard = cb.message.sent[0][1]
    buttons = [b for row in keyboard.inline_keyboard for b in row]
    admin_btn = [b for b in buttons if "Talk to Admin" in b.text]
    assert admin_btn and admin_btn[0].url
    assert "abirhasan6738" in admin_btn[0].url
    assert "reference" in admin_btn[0].url  # pre-filled step name


async def test_buy_reference_and_screenshot_show_step_help(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    msg = FakeMessage(text="AB12CD34EF", user_id=712)
    await buy_h.buy_reference(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.screenshot
    text = msg.sent[-1][0]
    assert "screenshot" in text.lower()
    labels = _button_labels(msg.sent[-1][1])
    assert any("Need help" in label for label in labels)


async def test_guided_buy_columns_added_to_old_db(engine):
    """A DB built before migration 0018 lacks both columns; the startup
    ensure must add them (this is what the Render DB needs). The
    buyer_password column (migration 0019) is covered the same way."""
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE users DROP COLUMN buy_guide_seen"))
        await conn.execute(text("ALTER TABLE orders DROP COLUMN buyer_email"))
        await conn.execute(text("ALTER TABLE orders DROP COLUMN buyer_password"))
    await ensure_guided_buy_columns(engine)
    async with engine.begin() as conn:
        user_cols = [r[1] for r in (await conn.execute(text("PRAGMA table_info(users)"))).all()]
        order_cols = [r[1] for r in (await conn.execute(text("PRAGMA table_info(orders)"))).all()]
    assert "buy_guide_seen" in user_cols
    assert "buyer_email" in order_cols
    assert "buyer_password" in order_cols
    # Second run is a no-op (idempotent).
    await ensure_guided_buy_columns(engine)


async def test_buy_full_flow_stores_email_and_tells_admin(
    session, session_factory, fake_state, tmp_path, monkeypatch,
):
    """End-to-end accounts buy: guide → package → qty button → email →
    password → method → TrxID → screenshot → confirm. The order
    carries the buyer email + password, and the admin DM shows both."""
    from sqlalchemy import select  # noqa: PLC0415
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    from app.models import Admin  # noqa: PLC0415
    from app.services import proofs as proofs_svc  # noqa: PLC0415
    from tests.test_admin_notifications import _seed_db_admin  # noqa: PLC0415

    user = await make_user(session, telegram_id=713, username="buyerfull")
    cat, product = await _accounts_product(session)
    method = await make_method(session)
    await _seed_db_admin(session)  # DB admin receives the admin DM
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)

    cb = FakeCallback("menu:buy", user_id=713)
    await buy_h.cb_buy_menu(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert "a few easy steps" in cb.message.edited[0][0]
    cb = FakeCallback("buy:guide:ok", user_id=713)
    await buy_h.cb_buy_guide_ok(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=713)
    await buy_h.cb_buy_category(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=713)
    await buy_h.cb_buy_package(cb, lang="en", session_factory=session_factory, state=fake_state)
    cb = FakeCallback("buy:qty:2", user_id=713)
    await buy_h.cb_buy_quantity(
        cb, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.email
    msg = FakeMessage(text="buyer@gmail.com", user_id=713)
    await buy_h.buy_email(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.password
    assert msg.sent[-1][0].startswith("Step 4/8")
    msg = FakeMessage(text="s3cret-pass", user_id=713)
    await buy_h.buy_password(
        msg, db_user=user, lang="en", state=fake_state, session_factory=session_factory)
    assert msg.deleted, "the password message must be deleted from the chat"
    assert fake_state.state == BuyStates.method
    assert fake_state.data["buyer_password"] == "s3cret-pass"
    cb = FakeCallback(f"buy:m:{method.id}", user_id=713)
    await buy_h.cb_buy_method(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert fake_state.state == BuyStates.reference
    assert "Step 6/8" in cb.message.edited[0][0]
    assert "Transaction History" in cb.message.edited[0][0]
    msg = FakeMessage(text="AB12CD34EF", user_id=713)
    await buy_h.buy_reference(msg, lang="en", state=fake_state, session_factory=session_factory)
    assert fake_state.state == BuyStates.screenshot
    bot = FakeBotMedia()
    msg = FakeMessage(user_id=713)
    msg.photo = [_fake_photo("uniqB")]
    msg.bot = bot
    await buy_h.buy_screenshot(msg, lang="en", state=fake_state)
    assert "buyer@gmail.com" in msg.sent[-1][0]  # summary shows the email
    assert "••••••" in msg.sent[-1][0]  # password shown only masked
    assert "s3cret-pass" not in msg.sent[-1][0]
    assert "Step 8/8" in msg.sent[-1][0]
    cb = FakeCallback("buy:confirm", user_id=713, bot=bot)
    await buy_h.cb_buy_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state)
    order = (await session.execute(select(Order))).scalars().first()
    assert order is not None
    assert order.buyer_email == "buyer@gmail.com"
    assert order.buyer_password == "s3cret-pass"
    assert order.status == "pending"
    assert order.total_amount == 100  # 2 x 50 BDT
    # The admin DM photo caption carries the buyer email + password.
    assert bot.sent_photos, "admin was not DM'd with the photo"
    caption = bot.sent_photos[0][2]
    assert "buyer@gmail.com" in caption
    assert "s3cret-pass" in caption
    assert order.order_number in caption
