"""Bot handlers with mocked Telegram objects (no live Telegram API)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from aiogram.filters import CommandObject

from app.bot.handlers import dashboard as dashboard_h
from app.bot.handlers import start as start_h
from app.bot.handlers.buy import BuyStates
from app.bot.handlers import buy as buy_h


class FakeState:
    def __init__(self):
        self.data: dict = {}
        self.state = None

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def set_data(self, data):
        self.data = dict(data)

    async def set_state(self, state):
        self.state = state

    async def get_state(self):
        # Mirror aiogram's FSMContext.get_state(): the "Group:state"
        # string, or None when no state is set.
        if self.state is None:
            return None
        return getattr(self.state, "state", None) or str(self.state)

    async def clear(self):
        self.data = {}
        self.state = None


class FakeMessage:
    def __init__(self, text="/start", user_id=601):
        self.text = text
        self.from_user = SimpleNamespace(id=user_id, username="tester", first_name="Tester")
        self.sent: list = []
        self.edited: list = []
        self.photo = None
        self.document = None
        self.bot = None
        self.deleted = False

    async def delete(self):
        self.deleted = True
        return None

    async def answer(self, text, reply_markup=None, **kwargs):
        self.sent.append((text, reply_markup))
        return None

    async def edit_text(self, text, reply_markup=None, **kwargs):
        self.edited.append((text, reply_markup))
        return None


class FakeCallback:
    def __init__(self, data, user_id=601, bot=None):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id, username="tester", first_name="Tester")
        self.message = FakeMessage(user_id=user_id)
        self.answered: list = []
        self.bot = bot

    async def answer(self, text=None, show_alert=False, **kwargs):
        self.answered.append((text, show_alert, kwargs))
        return None


class FakeBot:
    """Stand-in for aiogram Bot.get_chat_member in join tests."""

    def __init__(self, statuses):
        self.statuses = statuses  # chat_id -> status string (or Exception)

    async def get_chat_member(self, chat_id, user_id):
        status = self.statuses.get(chat_id, "left")
        if isinstance(status, Exception):
            raise status
        return SimpleNamespace(status=status)


@pytest.fixture
def fake_state():
    return FakeState()


async def test_start_new_user_shows_welcome(session, session_factory, fake_state):
    msg = FakeMessage("/start", user_id=601)
    cmd = CommandObject(prefix="/", command="start", mention=None, args=None)
    # Simulate the middleware having registered the user already.
    from app.services import users as users_svc  # noqa: PLC0415
    user, created = await users_svc.get_or_create_user(session, 601, "tester", "Tester")
    assert created is True
    await start_h.cmd_start(
        msg, cmd, db_user=user, lang="en",
        session_factory=session_factory, state=fake_state, user_created=True,
    )
    assert msg.sent, "welcome message should be sent"
    text = msg.sent[0][0]
    assert "PLAY POINT" in text
    keyboard = msg.sent[0][1]
    assert keyboard is not None
    # Language keyboard has Bangla + English buttons.
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert any("বাংলা" in label for label in labels)
    assert any("English" in label for label in labels)


async def test_start_returning_user_goes_to_dashboard(session, session_factory, fake_state):
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 602, "ret", "Returning")
    msg = FakeMessage("/start", user_id=602)
    cmd = CommandObject(prefix="/", command="start", mention=None, args=None)
    await start_h.cmd_start(
        msg, cmd, db_user=user, lang="en",
        session_factory=session_factory, state=fake_state, user_created=False,
    )
    assert msg.sent
    assert "Dashboard" in msg.sent[0][0]


async def test_language_callback_switches_to_bangla(session, session_factory, fake_state):
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 603, "lang", "Lang")
    cb = FakeCallback("lang:bn", user_id=603)
    await start_h.cb_language(
        cb, db_user=user, session_factory=session_factory, state=fake_state
    )
    assert cb.answered
    assert "বাংলা" in (cb.answered[0][0] or "")
    # The handler committed in its own session; refresh the test session's
    # cached copy before asserting.
    refreshed = await users_svc.get_user_by_telegram(session, 603)
    await session.refresh(refreshed)
    assert refreshed.language == "bn"
    assert refreshed.language_set is True
    # Dashboard was rendered (edit or new message).
    assert cb.message.edited or cb.message.sent


async def test_buy_menu_with_no_products_shows_not_configured(session, session_factory, fake_state):
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 604, "buyer", "Buyer")
    # Guided buy: returning user (guide already seen) goes straight to
    # the categories — the first-time guide is covered in test_guided_buy.
    await users_svc.mark_buy_guide_seen(session, user)
    cb = FakeCallback("menu:buy", user_id=604)
    await buy_h.cb_buy_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "Not configured" in text


async def test_buy_menu_lists_configured_products(session, session_factory, fake_state):
    from app.models import Category  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 605, "buyer2", "Buyer2")
    # Guided buy: returning user (guide already seen) — the first-time
    # guide itself is covered in test_guided_buy.
    await users_svc.mark_buy_guide_seen(session, user)
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    product = await products_svc.create_product(session, "100 Points", "buy", category_id=cat.id)
    await products_svc.set_price(session, product.id, buy_price="10.00")
    cb = FakeCallback("menu:buy", user_id=605)
    await buy_h.cb_buy_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "Choose what to buy" in text
    keyboard = cb.message.edited[0][1] if cb.message.edited else cb.message.sent[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert any("Play Points Accounts" in label for label in labels)


async def test_buy_category_lists_packages(session, session_factory, fake_state):
    from app.models import Category  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 607, "buyer3", "Buyer3")
    cat = Category(name="💳 Card Buy", kind="buy", sort_order=2)
    session.add(cat)
    await session.commit()
    product = await products_svc.create_product(session, "USA $10 Card", "buy", category_id=cat.id)
    await products_svc.set_price(session, product.id, buy_price="1200.00")
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=607)
    await buy_h.cb_buy_category(
        cb, lang="en", session_factory=session_factory, state=fake_state
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "Choose a package" in text
    keyboard = cb.message.edited[0][1] if cb.message.edited else cb.message.sent[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert any("USA $10 Card" in label for label in labels)


async def test_buy_accounts_category_lists_six_countries_and_email_note(session, session_factory, fake_state):
    # Buy -> Play Points Accounts (owner order 30 Nov 20:12): same country
    # list as Play Credits, 20 BDT per account, own email required.
    from app.models import Category  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 660, "buyer5", "Buyer5")
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    for country in ("🇺🇸 USA", "🇬🇧 UK", "🇯🇵 Japan", "🇭🇰 Hong Kong",
                    "🇸🇦 Saudi Arabia", "🇨🇭 Switzerland"):
        product = await products_svc.create_product(
            session, f"{country} Play Points Account", "buy", category_id=cat.id,
        )
        await products_svc.set_price(
            session, product.id, buy_price="20.00", min_qty="1", max_qty="10",
        )
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=660)
    await buy_h.cb_buy_category(
        cb, lang="en", session_factory=session_factory, state=fake_state
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "Choose a package" in text
    assert "Your own email is required" in text
    keyboard = cb.message.edited[0][1] if cb.message.edited else cb.message.sent[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    for country in ("USA", "UK", "Japan", "Hong Kong", "Saudi Arabia", "Switzerland"):
        assert any(country in label for label in labels)


async def test_buy_accounts_package_shows_email_note(session, session_factory, fake_state):
    from app.models import Category  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 661, "buyer6", "Buyer6")
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    product = await products_svc.create_product(
        session, "🇺🇸 USA Play Points Account", "buy", category_id=cat.id,
    )
    await products_svc.set_price(
        session, product.id, buy_price="20.00", min_qty="1", max_qty="10",
    )
    cb = FakeCallback(f"buy:pkg:{product.id}", user_id=661)
    await buy_h.cb_buy_package(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "USA Play Points Account" in text
    assert "Your own email is required" in text
    assert "1" in text and "10" in text  # quantity range 1-10


async def test_buy_accounts_total_is_qty_times_20(session, session_factory, fake_state):
    # 3 accounts x 20 BDT = 60.00 BDT total.
    from app.services import orders as orders_svc  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "🇬🇧 UK Play Points Account", "buy")
    await products_svc.set_price(
        session, product.id, buy_price="20.00", min_qty="1", max_qty="10",
    )
    method = await payments_svc.create_payment_method(
        session, "bKash", account_name="Nayeem Ahamed Abir",
        account_number="01326630510",
    )
    user = await make_user(session, telegram_id=662, username="buyer7")
    order = await orders_svc.create_buy_order(
        session, user, product_id=product.id, quantity=3,
        payment_method_id=method.id, payment_reference="TRX999",
    )
    from decimal import Decimal  # noqa: PLC0415
    assert order.total_amount == Decimal("60.00")
    assert order.unit_price == Decimal("20.00")


async def test_buy_category_with_no_products_shows_not_configured(session, session_factory, fake_state):
    from app.models import Category  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 608, "buyer4", "Buyer4")
    cat = Category(name="👤 Play Points Accounts", kind="buy", sort_order=1)
    session.add(cat)
    await session.commit()
    cb = FakeCallback(f"buy:cat:{cat.id}", user_id=608)
    await buy_h.cb_buy_category(
        cb, lang="en", session_factory=session_factory, state=fake_state
    )
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "Not configured" in text


async def test_dashboard_profile_renders(session, session_factory):
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 606, "prof", "Profile")
    cb = FakeCallback("menu:profile", user_id=606)
    await dashboard_h.cb_profile(cb, db_user=user, lang="en")
    text = (cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0])
    assert "606" in text
    assert "Profile" in text or "prof" in text


async def test_start_unverified_user_sees_join_screen(monkeypatch, session, session_factory, fake_state):
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 609, "joiner", "Joiner")
        assert user.join_verified is False
        msg = FakeMessage("/start", user_id=609)
        cmd = CommandObject(prefix="/", command="start", mention=None, args=None)
        await start_h.cmd_start(
            msg, cmd, db_user=user, lang="en",
            session_factory=session_factory, state=fake_state, user_created=False,
        )
        text = msg.sent[0][0]
        assert "join our groups" in text
        keyboard = msg.sent[0][1]
        labels = [b.text for row in keyboard.inline_keyboard for b in row]
        assert any("Payment Proof" in label for label in labels)
        assert any("Main & Support Group" in label for label in labels)
        assert any("Verify" in label for label in labels)
        urls = [b.url for row in keyboard.inline_keyboard for b in row if b.url]
        assert "https://t.me/+QcDsvtIQMXxjYWI1" in urls
        assert "https://t.me/+5ImL-ulVZQFlZGFl" in urls
    finally:
        get_settings.cache_clear()


async def test_start_verified_user_goes_to_dashboard(monkeypatch, session, session_factory, fake_state):
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 610, "verified", "Verified")
        user.join_verified = True
        await session.commit()
        msg = FakeMessage("/start", user_id=610)
        cmd = CommandObject(prefix="/", command="start", mention=None, args=None)
        await start_h.cmd_start(
            msg, cmd, db_user=user, lang="en",
            session_factory=session_factory, state=fake_state, user_created=False,
        )
        text = msg.sent[0][0]
        assert "PLAY POINT Dashboard" in text
    finally:
        get_settings.cache_clear()


async def test_start_admin_bypasses_join(monkeypatch, session, session_factory, fake_state):
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    monkeypatch.setenv("ADMIN_IDS", "8502501681")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 8502501681, "admin", "Admin")
        msg = FakeMessage("/start", user_id=8502501681)
        cmd = CommandObject(prefix="/", command="start", mention=None, args=None)
        await start_h.cmd_start(
            msg, cmd, db_user=user, lang="en",
            session_factory=session_factory, state=fake_state, user_created=False,
        )
        text = msg.sent[0][0]
        assert "PLAY POINT Dashboard" in text
    finally:
        get_settings.cache_clear()


async def test_verify_join_success_marks_verified(monkeypatch, session, session_factory):
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 611, "joiner2", "Joiner2")
        bot = FakeBot({-1006095775950: "member", -5362892194: "member"})
        cb = FakeCallback("join:verify", user_id=611, bot=bot)
        await join_h.cb_verify_join(
            cb, db_user=user, lang="en", session_factory=session_factory
        )
        await session.refresh(user)
        assert user.join_verified is True
        # Fresh user has never picked a language: the picker comes BEFORE
        # the dashboard, not the dashboard itself.
        text = cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0]
        assert "Choose your language" in text
        keyboard = cb.message.edited[0][1] if cb.message.edited else cb.message.sent[0][1]
        labels = [b.text for row in keyboard.inline_keyboard for b in row]
        assert any("বাংলা" in label for label in labels)
        assert any("English" in label for label in labels)
    finally:
        get_settings.cache_clear()


async def test_verify_join_with_language_set_goes_to_dashboard(monkeypatch, session, session_factory):
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 614, "joiner5", "Joiner5")
        await users_svc.set_language(session, user, "bn")
        bot = FakeBot({-1006095775950: "member", -5362892194: "member"})
        cb = FakeCallback("join:verify", user_id=614, bot=bot)
        await join_h.cb_verify_join(
            cb, db_user=user, lang="bn", session_factory=session_factory
        )
        await session.refresh(user)
        assert user.join_verified is True
        text = cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0]
        # Dashboard rendered in the user's chosen language (bn here).
        assert "PLAY POINT" in text
        assert "ড্যাশবোর্ড" in text
        assert "Choose your language" not in text
    finally:
        get_settings.cache_clear()


async def test_verify_join_missing_one_group(monkeypatch, session, session_factory):
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 612, "joiner3", "Joiner3")
        bot = FakeBot({-1006095775950: "member", -5362892194: "left"})
        cb = FakeCallback("join:verify", user_id=612, bot=bot)
        await join_h.cb_verify_join(
            cb, db_user=user, lang="en", session_factory=session_factory
        )
        await session.refresh(user)
        assert user.join_verified is False
        text = cb.message.edited[0][0] if cb.message.edited else cb.message.sent[0][0]
        assert "haven't joined" in text
        assert "Main & Support Group" in text
    finally:
        get_settings.cache_clear()


async def test_verify_join_check_failure_alerts(monkeypatch, session, session_factory):
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        user, _ = await users_svc.get_or_create_user(session, 613, "joiner4", "Joiner4")
        bot = FakeBot({-1006095775950: RuntimeError("boom")})
        cb = FakeCallback("join:verify", user_id=613, bot=bot)
        await join_h.cb_verify_join(
            cb, db_user=user, lang="en", session_factory=session_factory
        )
        assert cb.answered, "should alert on check failure"
        assert cb.answered[0][1] is True  # show_alert
    finally:
        get_settings.cache_clear()


async def make_coupon(session, name="$1 Coupon", sell_rate=None):
    from app.services import products as products_svc  # noqa: PLC0415
    product = await products_svc.create_product(session, name, "coupon")
    # Coupons are fixed one-tap items (owner fix 30 Nov 20:36): min == max
    # == 1, so tapping one goes straight to the confirm estimate.
    await products_svc.set_price(
        session, product.id, sell_rate=sell_rate, min_qty="1", max_qty="1",
    )
    return product


async def test_coupon_sell_menu_lists_coupons(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    for name in ("$1 Coupon", "$2 Coupon", "$3 Coupon", "$4 Coupon",
                 "95% $4 Coupon", "95% $10 Coupon"):
        await make_coupon(session, name)
    cb = FakeCallback("menu:coupon_sell", user_id=620)
    await sell_h.cb_coupon_sell_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Choose the coupon" in text
    keyboard = cb.message.edited[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    for name in ("$1 Coupon", "$2 Coupon", "$3 Coupon", "$4 Coupon",
                 "95% $4 Coupon", "95% $10 Coupon"):
        assert name in labels


async def test_coupon_tap_without_price_shows_not_configured(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    product = await make_coupon(session, "$1 Coupon", sell_rate=None)
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=621)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Not configured yet" in text


async def test_coupon_tap_goes_straight_to_confirm(session, session_factory, fake_state):
    # Coupons are fixed items (owner fix 30 Nov 20:36): tap -> straight to
    # the confirm estimate, no quantity prompt. $1 Coupon = 85.00 BDT total.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await make_coupon(session, "$1 Coupon", sell_rate="85.00")
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=622)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "$1 Coupon" in text
    assert "Estimated payout: 85.00 BDT" in text
    assert "quantity" not in text.lower()
    assert "per unit" not in text.lower()
    assert fake_state.data["category"] == "coupon"
    from decimal import Decimal  # noqa: PLC0415
    assert Decimal(fake_state.data["quantity"]) == Decimal("1")
    assert fake_state.state is None  # never entered the quantity state
    user = await make_user(session, telegram_id=622)
    cb2 = FakeCallback("sell:confirm", user_id=622)
    await sell_h.cb_sell_confirm(
        cb2, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    # Coupon cashback (owner order 2 Dec 2026): Confirm no longer creates
    # the order — it asks for the GPA Order ID first, and the order is
    # created only after the GPA ID + Budget & history screenshot arrive.
    confirm_text = cb2.message.edited[0][0]
    assert "Google Play Order ID" in confirm_text
    assert "GPA." in confirm_text
    assert fake_state.state == sell_h.SellStates.gpa_id


async def test_playpass_menu_no_products_shows_not_configured(session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    cb = FakeCallback("menu:playpass_sell", user_id=630)
    await sell_h.cb_playpass_sell_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Not configured yet" in text


async def test_playpass_tap_goes_straight_to_confirm(session, session_factory, fake_state):
    # PlayPass offers are fixed items (owner fix 30 Nov 20:46): tap ->
    # straight to the confirm estimate, no quantity prompt.
    # PlayPass 1 Month = 150.00 BDT total.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "PlayPass 1 Month", "playpass_offer")
    await products_svc.set_price(
        session, product.id, sell_rate="150.00", min_qty="1", max_qty="1",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=631)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "PlayPass 1 Month" in text
    assert "Estimated payout: 150.00 BDT" in text
    assert "quantity" not in text.lower()
    assert fake_state.data["category"] == "playpass_offer"
    from decimal import Decimal  # noqa: PLC0415
    assert Decimal(fake_state.data["quantity"]) == Decimal("1")
    assert fake_state.state is None  # never entered the quantity state
    user = await make_user(session, telegram_id=631)
    cb2 = FakeCallback("sell:confirm", user_id=631)
    await sell_h.cb_sell_confirm(
        cb2, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    confirm_text = cb2.message.edited[0][0]
    assert "Sell order created" in confirm_text
    assert "Payout: 150.00 BDT" in confirm_text


async def test_free_items_menu_lists_avira_without_stock_dot(fake_state):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    cb = FakeCallback("menu:free_items", user_id=640)
    await free_h.cb_free_items_menu(cb, lang="en", state=fake_state)
    text = cb.message.edited[0][0]
    assert "Choose a free item" in text
    keyboard = cb.message.edited[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert "✨ Avira Phantom VPN (3 Months) — Free" in labels
    assert not any("Proton" in label for label in labels)
    assert not any("🟢" in label or "🔴" in label for label in labels)


async def test_free_avira_detail_gated_no_link_before_claim(session, session_factory, fake_state):
    """Loophole fix (owner order 4 Dec 2026): the pre-claim Avira
    card shows the steps and the claim button, but NO trial link —
    the link appears only after claiming."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 642, "carder2", "Carder2")
    cb = FakeCallback("free:avira", user_id=642)
    await free_h.cb_free_avira(cb, db_user=user, lang="en", session_factory=session_factory)
    text = cb.message.edited[0][0]
    assert "Avira Phantom VPN (3 Months)" in text
    assert "Price: Free" in text
    assert "Accept and install" in text
    assert "Stock" not in text
    keyboard = cb.message.edited[0][1]
    url_buttons = [b for row in keyboard.inline_keyboard for b in row if b.url]
    assert url_buttons == []
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert not any("কিনুন" in label for label in labels)
    assert any("Avira" in label for label in labels)


async def test_free_country_picker_usa_free_others_50_bdt(session, session_factory, fake_state):
    """Owner order 1 Dec 2026: FREE is USA-only. The picker shows the
    country (no 'Play Credit' suffix), USA — FREE, others — 50 BDT,
    and the note below says free is just for USA."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 670, "freecheck", "FreeCheck")
    await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await products_svc.create_product(session, "🇬🇧 UK Play Credit", "play_credit")
    await session.commit()
    cb = FakeCallback("free:playpoints", user_id=670)
    await free_h.cb_free_playpoints(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "only for USA" in text
    assert "50 BDT" in text
    keyboard = cb.message.edited[0][1]
    labels = [b.text for row in keyboard.inline_keyboard for b in row]
    assert "🇺🇸 USA — 🆓 FREE" in labels
    assert "🇬🇧 UK — 50 BDT" in labels
    assert not any("Play Credit" in label for label in labels)


async def test_free_usa_country_goes_to_email(session, session_factory, fake_state):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.bot.handlers.free_items import FreeAccountStates  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 671, "usacheck", "UsaCheck")
    usa = await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await session.commit()
    cb = FakeCallback(f"free:pp:country:{usa.id}", user_id=671)
    await free_h.cb_free_pp_country(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.state == FreeAccountStates.email
    assert "email" in cb.message.edited[0][0].lower()


async def test_free_uk_country_offers_buy_for_50_bdt(session, session_factory, fake_state):
    """Non-USA tap: no free request — the user is offered the Buy flow
    for the same country (buy:pkg:* handled by the buy router)."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.bot.handlers.free_items import FreeAccountStates  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_buy_product  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 672, "ukcheck", "UkCheck")
    uk = await products_svc.create_product(session, "🇬🇧 UK Play Credit", "play_credit")
    buy_uk = await make_buy_product(session, "🇬🇧 UK Play Points Account", buy_price="50.00")
    await session.commit()
    cb = FakeCallback(f"free:pp:country:{uk.id}", user_id=672)
    await free_h.cb_free_pp_country(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.state != FreeAccountStates.email
    text = cb.message.edited[0][0]
    assert "50 BDT" in text
    assert "not free" in text
    keyboard = cb.message.edited[0][1]
    callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row]
    assert f"buy:pkg:{buy_uk.id}" in callbacks


async def test_free_new_password_flow(session, session_factory, fake_state):
    """Owner order 1 Dec 2026: after the admin marks the password
    incorrect, the user taps 'Send new password', types the NEW one —
    it replaces the old password and the admins are told to retry."""
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.bot.handlers.free_items import FreeAccountStates  # noqa: PLC0415
    from app.services import free_accounts as free_acct_svc  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    from tests.conftest import make_sell_product  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 771, "pwuser", "PwUser")
    product = await make_sell_product(session, kind="play_credit")
    await session.commit()
    async with session_factory() as s:
        req = await free_acct_svc.create_request(s, user, product.id, "a@gmail.com", "oldpw")
        await free_acct_svc.mark_password_incorrect(s, req.id, 8502501681)
    cb = FakeCallback(f"free:pp:new_password:{req.id}", user_id=771)
    await free_h.cb_free_pp_new_password(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.state == FreeAccountStates.new_password
    assert "NEW password" in cb.message.edited[0][0]
    msg = FakeMessage("brandnewpw99", user_id=771)
    await fake_state.update_data(new_password_req_id=req.id)
    await free_h.msg_free_pp_new_password(
        msg, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "New password saved" in msg.sent[0][0]
    async with session_factory() as s:
        fresh = await free_acct_svc.get_request(s, req.id)
        assert fresh.password == "brandnewpw99"
        assert fresh.password_incorrect is False


async def test_missing_groups_and_leave_guard(session, session_factory, monkeypatch, fake_state):
    """Owner order 1 Dec 2026 (MUST): a user who leaves ANY group loses
    bot access until they re-join; membership is checked live."""
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.bot.middlewares import UserMiddleware  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415
    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        bot = FakeBot({-1006095775950: "member", -5362892194: "member"})
        assert await join_h.missing_groups(bot, 680) == []
        bot_left = FakeBot({-1006095775950: "left", -5362892194: "member"})
        assert await join_h.missing_groups(bot_left, 680) == ["Payment Proof"]
        bot_err = FakeBot({-1006095775950: Exception("boom"), -5362892194: "member"})
        assert await join_h.missing_groups(bot_err, 680) is None

        # Leave-guard: a verified user who left a group is blocked and
        # their verified flag is revoked; a member passes through.
        async def _ok(event, data):
            return "passed"

        class FakePrivateMessage(FakeMessage):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.chat = SimpleNamespace(type="private")

        user, _ = await users_svc.get_or_create_user(session, 681, "leaver", "Leaver")
        user.join_verified = True
        await session.commit()
        mw = UserMiddleware(session_factory)
        msg = FakePrivateMessage("/start", user_id=681)
        result = await mw(_ok, msg, {"bot": bot_left})
        # Blocked (handler never ran) and the verified flag is revoked.
        # (The reply itself is best-effort; the join screen text +
        # keyboard are covered by the join-screen tests.)
        assert result is None
        async with session_factory() as s:
            fresh = await users_svc.get_user_by_telegram(s, 681)
            assert fresh.join_verified is False

        user2, _ = await users_svc.get_or_create_user(session, 682, "stayer", "Stayer")
        user2.join_verified = True
        await session.commit()
        msg2 = FakePrivateMessage("/start", user_id=682)
        assert await mw(_ok, msg2, {"bot": bot}) == "passed"
        # No bot in data (e.g. tests / webhooks without one) — skip check.
        msg3 = FakePrivateMessage("/start", user_id=682)
        assert await mw(_ok, msg3, {}) == "passed"
    finally:
        get_settings.cache_clear()


async def test_free_avira_legacy_claim_button_shows_gated_card(session, session_factory, fake_state):
    from app.bot.handlers import free_items as free_h  # noqa: PLC0415
    from app.services import users as users_svc  # noqa: PLC0415
    user, _ = await users_svc.get_or_create_user(session, 643, "legacy2", "Legacy2")
    cb = FakeCallback("free:avira:claim", user_id=643)
    await free_h.cb_free_avira_claim_legacy(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    text = cb.message.edited[0][0]
    assert "Accept and install" in text
    url_buttons = [b for row in cb.message.edited[0][1].inline_keyboard for b in row if b.url]
    assert url_buttons == []  # the gated card shows no link either


async def test_display_labels():
    from app.bot.display import (  # noqa: PLC0415
        activity_label,
        category_label,
        kind_label,
        status_label,
        txn_kind_label,
    )
    assert status_label("pending", "en") == "Pending"
    assert status_label("under_review", "bn") == "Under Review"
    assert status_label("completed", "bn") == "সম্পন্ন"
    assert status_label("cancellation_requested", "en") == "Cancellation Requested"
    assert kind_label("quick_sell", "en") == "Quick Sell"
    assert kind_label("sell", "bn") == "বিক্রি"
    assert category_label("play_credit", "en") == "Play Credit"
    assert category_label("coupon", "bn") == "ডিসকাউন্ট কুপন"
    assert category_label("playpass_offer", "en") == "PlayPass Offer"
    assert txn_kind_label("sell_pending", "en") == "Sell — payout pending"
    assert txn_kind_label("deposit", "bn") == "ডিপোজিট"
    assert activity_label("user.suspend", "bn") == "অ্যাকাউন্ট স্থগিত"
    # Unknown codes are prettified, never shown raw.
    assert status_label("weird_status", "en") == "Weird Status"
    assert txn_kind_label("some_new_kind", "en") == "Some New Kind"


async def test_order_text_sell_shows_payout_not_total(session):
    from app.bot.handlers.orders import order_text  # noqa: PLC0415
    from app.models import Order  # noqa: PLC0415
    from datetime import datetime
    from decimal import Decimal
    order = Order(
        order_number="PP-20261130-000001", user_id=1, kind="sell",
        created_at=datetime(2026, 11, 30, 15, 0),
        category="play_credit", quantity=Decimal("10"),
        unit_price=Decimal("8.00"), total_amount=Decimal("80.00"),
        payout_amount=Decimal("80.00"), status="pending",
    )
    text = order_text(order, "en")
    assert "Status: Pending" in text
    assert "Kind: Sell (Play Credit)" in text
    assert "Payout: 80.00 BDT" in text
    assert "Total:" not in text
    text_bn = order_text(order, "bn")
    assert "বিক্রি" in text_bn


async def test_order_text_buy_shows_total_not_payout(session):
    from app.bot.handlers.orders import order_text  # noqa: PLC0415
    from app.models import Order  # noqa: PLC0415
    from datetime import datetime
    from decimal import Decimal
    order = Order(
        order_number="PP-20261130-000002", user_id=1, kind="buy",
        created_at=datetime(2026, 11, 30, 15, 0),
        category=None, quantity=Decimal("5"),
        unit_price=Decimal("10.00"), total_amount=Decimal("50.00"),
        payout_amount=None, status="under_review",
    )
    text = order_text(order, "en")
    assert "Total: 50.00 BDT" in text
    assert "Payout:" not in text
    assert "Status: Under Review" in text


async def test_activity_empty_state(session_factory, fake_state):
    from app.bot.handlers import dashboard as dash_h  # noqa: PLC0415
    user = SimpleNamespace(id=640, telegram_id=640, first_name="NoAct")
    cb = FakeCallback("menu:activity", user_id=640)
    await dash_h.cb_activity(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    assert "No activity yet" in cb.message.edited[0][0]


async def test_receipts_empty_state(session_factory):
    from app.bot.handlers import dashboard as dash_h  # noqa: PLC0415
    user = SimpleNamespace(id=641, telegram_id=641)
    cb = FakeCallback("menu:receipts", user_id=641)
    await dash_h.cb_receipts(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    assert "No receipts yet" in cb.message.edited[0][0]


async def test_cancel_menu_empty_state(session_factory):
    from app.bot.handlers import orders as orders_h  # noqa: PLC0415
    user = SimpleNamespace(id=642, telegram_id=642)
    cb = FakeCallback("menu:cancel", user_id=642)
    await orders_h.cb_cancel_menu(
        cb, db_user=user, lang="en", session_factory=session_factory,
    )
    assert "No orders can be cancelled" in cb.message.edited[0][0]


async def test_wallet_keyboard_is_bilingual():
    from app.bot.keyboards import wallet_keyboard  # noqa: PLC0415
    labels_en = [b.text for row in wallet_keyboard("en").inline_keyboard for b in row]
    labels_bn = [b.text for row in wallet_keyboard("bn").inline_keyboard for b in row]
    # Money IN = ⬇️ (into the wallet), money OUT = ⬆️ (out of it)
    # — arrows swapped by owner order 30 Nov 20:49.
    assert "⬇️ Deposit" in labels_en
    assert "⬇️ ডিপোজিট" in labels_bn
    assert "⬆️ Withdraw" in labels_en
    assert "⬆️ উত্তোলন" in labels_bn


async def test_stale_quick_sell_button_opens_playpass(session_factory, fake_state):
    # Old dashboard messages still carry the removed Quick Sell button —
    # tapping it must open PlayPass Offer Sell, not the removed flow.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    cb = FakeCallback("menu:quick_sell", user_id=632)
    await sell_h.cb_quick_sell_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Not configured yet" in text
    assert "Quick Sell" not in text


async def test_sell_menu_has_play_credit_and_point_sell():
    from app.bot.keyboards import sell_category_keyboard  # noqa: PLC0415
    kb = sell_category_keyboard("en")
    buttons = [(b.text, b.callback_data) for row in kb.inline_keyboard for b in row]
    assert ("🎮 Play Credit", "sell:cat:play_credit") in buttons
    assert ("🪙 Point Sell", "sell:cat:point_sell") in buttons


async def test_point_sell_category_lists_ten_packages(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    for size in (200, 400, 600, 800, 1000, 1200, 1400, 1600, 1800, 2000):
        product = await products_svc.create_product(session, f"{size} Points", "point_sell")
        await products_svc.set_price(
            session, product.id, sell_rate=None, min_qty=str(size), max_qty=str(size),
        )
    cb = FakeCallback("sell:cat:point_sell", user_id=650)
    await sell_h.cb_sell_category(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text, markup = cb.message.edited[0]
    assert "Choose a package:" in text
    assert "country" not in text.lower()
    labels = [b.text for row in markup.inline_keyboard for b in row]
    assert "200 Points" in labels and "2000 Points" in labels
    assert len([label for label in labels if label.endswith("Points")]) == 10


async def test_point_sell_tap_goes_straight_to_confirm(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "200 Points", "point_sell")
    await products_svc.set_price(
        session, product.id, sell_rate="200.00", min_qty="200", max_qty="200",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=651)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text, markup = cb.message.edited[0]
    # No quantity prompt — the package size IS the quantity.
    assert "200 Points" in text
    # sell_rate is the TOTAL package price (200 BDT), not a per-point rate.
    assert "Estimated payout: 200.00 BDT" in text
    assert "quantity" not in text.lower()
    assert "per unit" not in text.lower()
    from decimal import Decimal  # noqa: PLC0415
    assert Decimal(fake_state.data["quantity"]) == Decimal("200")
    assert fake_state.state is None  # never entered the quantity state
    user = await make_user(session, telegram_id=651)
    cb2 = FakeCallback("sell:confirm", user_id=651)
    await sell_h.cb_sell_confirm(
        cb2, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    confirm_text = cb2.message.edited[0][0]
    assert "Sell order created" in confirm_text
    assert "Payout: 200.00 BDT" in confirm_text


async def test_point_sell_package_payout_is_exact(session, session_factory, fake_state):
    # 600 Points = 850 BDT total. A per-point rate (850/600 = 1.4166...)
    # would round to 850.02 — the package total must stay exact.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    product = await products_svc.create_product(session, "600 Points", "point_sell")
    await products_svc.set_price(
        session, product.id, sell_rate="850.00", min_qty="600", max_qty="600",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=654)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Estimated payout: 850.00 BDT" in text
    assert "850.02" not in text


async def test_star_sell_menu_lists_six_packages(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    for size, total in ((150, "165.00"), (250, "275.00"), (350, "385.00"),
                        (500, "550.00"), (750, "825.00"), (1000, "1100.00")):
        product = await products_svc.create_product(session, f"{size} Stars", "star")
        await products_svc.set_price(
            session, product.id, sell_rate=total, min_qty=str(size), max_qty=str(size),
        )
    cb = FakeCallback("menu:star_sell", user_id=655)
    await sell_h.cb_star_sell_menu(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text, markup = cb.message.edited[0]
    assert "Choose stars:" in text
    labels = [b.text for row in markup.inline_keyboard for b in row]
    for size, total in ((150, "165.00"), (250, "275.00"), (350, "385.00"),
                        (500, "550.00"), (750, "825.00"), (1000, "1,100.00")):
        assert f"{size} Stars — {total} BDT" in labels
    assert len([label for label in labels if " Stars — " in label]) == 6
    # Custom Amount sits in the same menu (owner order 30 Nov 19:51).
    custom = await products_svc.create_product(session, "✏️ Custom Amount", "star")
    await products_svc.set_price(
        session, custom.id, sell_rate=None, min_qty="1", max_qty="100000",
    )
    cb2 = FakeCallback("menu:star_sell", user_id=655)
    await sell_h.cb_star_sell_menu(
        cb2, lang="en", session_factory=session_factory, state=fake_state,
    )
    labels2 = [b.text for row in cb2.message.edited[0][1].inline_keyboard for b in row]
    assert "✏️ Custom Amount" in labels2


async def test_star_tap_goes_straight_to_confirm(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "150 Stars", "star")
    await products_svc.set_price(
        session, product.id, sell_rate="165.00", min_qty="150", max_qty="150",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=656)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text, markup = cb.message.edited[0]
    # No quantity prompt — the package size IS the quantity; 150 x 1.1 = 165.
    assert "150 Stars" in text
    assert "Estimated payout: 165.00 BDT" in text
    assert "quantity" not in text.lower()
    assert "per unit" not in text.lower()
    from decimal import Decimal  # noqa: PLC0415
    assert Decimal(fake_state.data["quantity"]) == Decimal("150")
    assert fake_state.state is None  # never entered the quantity state
    user = await make_user(session, telegram_id=656)
    cb2 = FakeCallback("sell:confirm", user_id=656)
    await sell_h.cb_sell_confirm(
        cb2, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    confirm_text = cb2.message.edited[0][0]
    assert "Sell order created" in confirm_text
    assert "Payout: 165.00 BDT" in confirm_text


async def test_star_category_title_is_not_country(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    product = await products_svc.create_product(session, "500 Stars", "star")
    await products_svc.set_price(
        session, product.id, sell_rate="550.00", min_qty="500", max_qty="500",
    )
    cb = FakeCallback("sell:cat:star", user_id=657)
    await sell_h.cb_sell_category(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "Choose stars:" in text
    assert "country" not in text.lower()


async def test_dashboard_has_star_sell_button():
    from app.bot.keyboards import dashboard_keyboard  # noqa: PLC0415
    kb = dashboard_keyboard("en")
    buttons = [(b.text, b.callback_data) for row in kb.inline_keyboard for b in row]
    assert ("⭐ Star Sell", "menu:star_sell") in buttons


async def test_point_sell_tap_without_rate_shows_not_configured(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    product = await products_svc.create_product(session, "400 Points", "point_sell")
    await products_svc.set_price(
        session, product.id, sell_rate=None, min_qty="400", max_qty="400",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=652)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "Not configured yet" in cb.message.edited[0][0]


async def test_point_sell_custom_amount_connects_to_admin(session, session_factory, fake_state):
    # Custom Amount: tap -> type any amount (e.g. 985) -> the request goes
    # to the admin (ticket + admin DM) and the user gets a Contact button.
    # No rate is needed for this flow.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "✏️ Custom Amount", "point_sell")
    await products_svc.set_price(
        session, product.id, sell_rate=None, min_qty="1", max_qty="100000",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=653)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    prompt = cb.message.edited[0][0]
    assert "Enter the amount of points" in prompt
    assert "Not configured" not in prompt
    assert fake_state.state is sell_h.SellStates.custom_amount

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))

    user = await make_user(session, telegram_id=653, username="customseller")
    msg = FakeMessage(text="985", user_id=653)
    msg.bot = FakeBotSend()
    await sell_h.sell_custom_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    reply, markup = msg.sent[0]
    assert "Request sent!" in reply
    assert "985 points" in reply
    contact = [b for row in markup.inline_keyboard for b in row if b.url]
    assert contact and contact[0].url == "https://t.me/abirhasan6738"
    # Ticket saved + admin notified.
    from sqlalchemy import select  # noqa: PLC0415
    from app.models import SupportTicket  # noqa: PLC0415
    tickets = list((await session.execute(select(SupportTicket))).scalars().all())
    assert len(tickets) == 1
    assert "985" in tickets[0].subject
    assert tickets[0].user_id == user.id
    assert msg.bot.sent, "admin was not notified"
    assert "985 points" in msg.bot.sent[0][1]
    assert "653" in msg.bot.sent[0][1]


async def test_star_custom_amount_connects_to_admin(session, session_factory, fake_state):
    # Star Custom Amount (owner order 30 Nov 19:51): tap -> type any amount
    # (e.g. 200) -> the request goes to the admin (ticket + admin DM) and
    # the user gets a Contact button. No rate is needed for this flow.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "✏️ Custom Amount", "star")
    await products_svc.set_price(
        session, product.id, sell_rate=None, min_qty="1", max_qty="100000",
    )
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=658)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    prompt = cb.message.edited[0][0]
    assert "Enter the amount of stars" in prompt
    assert "Not configured" not in prompt
    assert fake_state.state is sell_h.SellStates.custom_amount

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))

    user = await make_user(session, telegram_id=658, username="starseller")
    msg = FakeMessage(text="200", user_id=658)
    msg.bot = FakeBotSend()
    await sell_h.sell_custom_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    reply, markup = msg.sent[0]
    assert "Request sent!" in reply
    assert "200 stars" in reply
    contact = [b for row in markup.inline_keyboard for b in row if b.url]
    assert contact and contact[0].url == "https://t.me/abirhasan6738"
    # Ticket saved + admin notified — wording says stars, not points.
    from sqlalchemy import select  # noqa: PLC0415
    from app.models import SupportTicket  # noqa: PLC0415
    tickets = list((await session.execute(select(SupportTicket))).scalars().all())
    assert len(tickets) == 1
    assert "200 stars" in tickets[0].subject
    assert tickets[0].user_id == user.id
    assert msg.bot.sent, "admin was not notified"
    assert "200 stars" in msg.bot.sent[0][1]
    assert "658" in msg.bot.sent[0][1]


async def test_qty_str_never_shows_trailing_zeros():
    from app.utils import qty_str  # noqa: PLC0415
    from decimal import Decimal
    assert qty_str(Decimal("1.0000")) == "1"
    assert qty_str(Decimal("1000.0000")) == "1,000"
    assert qty_str(Decimal("200.0000")) == "200"
    assert qty_str(Decimal("1.5000")) == "1.5"
    assert qty_str(None) == "—"


async def test_quantity_prompt_shows_clean_numbers(session, session_factory, fake_state):
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    product = await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await products_svc.set_price(session, product.id, sell_rate="60.00")
    cb = FakeCallback(f"sell:prod:{product.id}", user_id=655)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "(min 1 – max 1,000)" in text
    assert "1.0000" not in text


async def test_new_sell_order_dms_admin_with_amount_status_and_id(session, session_factory, fake_state):
    # Every new order DMs the admin: order ID + seller + product + quantity
    # + payout + status, with Approve/Reject buttons in the DM itself.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "1200 Points", "point_sell")
    await products_svc.set_price(
        session, product.id, sell_rate="1750.00", min_qty="1200", max_qty="1200",
    )

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text, reply_markup=None):
            self.sent.append((chat_id, text, reply_markup))

    user = await make_user(session, telegram_id=658, username="seller1")
    fake_state.data = {
        "category": "point_sell", "quantity": "1200",
        "product_id": str(product.id),
    }
    cb = FakeCallback("sell:confirm", user_id=658, bot=FakeBotSend())
    await sell_h.cb_sell_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    confirm_text = cb.message.edited[0][0]
    assert "Sell order created" in confirm_text
    # The order-created reply has a DM Admin button for the seller, with the
    # order details pre-filled in the message text.
    from urllib.parse import unquote  # noqa: PLC0415
    reply_markup = cb.message.edited[0][1]
    reply_buttons = [b for row in reply_markup.inline_keyboard for b in row]
    contact = [b for b in reply_buttons if b.url]
    assert contact and contact[0].url.startswith("https://t.me/abirhasan6738?text=")
    prefill = unquote(contact[0].url)
    assert "Order ID" in prefill and "PP-" in prefill
    assert "1,750.00" in prefill and "Pending" in prefill
    assert "Talk to Admin" in contact[0].text
    assert cb.bot.sent, "admin was not DM'd about the new order"
    chat_id, dm_text, markup = cb.bot.sent[0]
    assert "New sell order" in dm_text
    assert "PP-" in dm_text  # order ID
    assert "seller1" in dm_text
    assert "1200 Points" in dm_text
    assert "1,750.00 BDT" in dm_text  # payout
    assert "Status: Pending" in dm_text
    buttons = [b for row in markup.inline_keyboard for b in row]
    assert any(b.callback_data and b.callback_data.startswith("admin:ord:approve:") for b in buttons)
    assert any(b.callback_data and b.callback_data.startswith("admin:ord:reject:") for b in buttons)
    dm = [b for b in buttons if b.url]
    assert dm and dm[0].text == "💬 DM Seller"
    assert dm[0].url == "https://t.me/seller1"


async def test_order_created_keyboard_prefills_order_details():
    from urllib.parse import parse_qs, urlparse  # noqa: PLC0415
    from app.bot.keyboards import order_created_keyboard  # noqa: PLC0415
    kb = order_created_keyboard(
        "en", order_number="PP-20261130-123456", amount="2,200.00",
    )
    contact = [b for row in kb.inline_keyboard for b in row if b.url][0]
    assert contact.url.startswith("https://t.me/abirhasan6738?text=")
    prefill = parse_qs(urlparse(contact.url).query)["text"][0]
    assert prefill == (
        "Hi! I need help with my order.\n"
        "🆔 Order ID: PP-20261130-123456\n"
        "💰 Payout: 2,200.00 BDT\n"
        "📌 Status: Pending"
    )
    # No order details -> plain admin link, still works.
    kb2 = order_created_keyboard("en")
    contact2 = [b for row in kb2.inline_keyboard for b in row if b.url][0]
    assert contact2.url == "https://t.me/abirhasan6738"


async def test_user_dm_url_falls_back_to_id_link():
    from app.bot.handlers.common import user_dm_url  # noqa: PLC0415
    assert user_dm_url("seller1", 658) == "https://t.me/seller1"
    assert user_dm_url(None, 658) == "tg://user?id=658"
    assert user_dm_url("", 658) == "tg://user?id=658"


async def test_new_buy_order_dms_admin_with_amount_status_and_id(session, session_factory, fake_state, tmp_path, monkeypatch):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import products as products_svc  # noqa: PLC0415
    from app.services import proofs as proofs_svc  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    product = await products_svc.create_product(session, "Test Pack", "buy")
    await products_svc.set_price(session, product.id, buy_price="500.00")
    method = await payments_svc.create_payment_method(
        session, "bKash", account_name="Nayeem Ahamed Abir",
        account_number="01326630510",
    )

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text, reply_markup=None):
            self.sent.append((chat_id, text, reply_markup))

    user = await make_user(session, telegram_id=659, username="buyer1")
    # The confirm step now requires the screenshot the buyer sent in the
    # previous step: a real temp proof file in the (monkeypatched) proof dir.
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    tmp_proof = tmp_path / "tmp_fake.jpg"
    tmp_proof.write_bytes(b"fake-jpeg-bytes")
    fake_state.data = {
        "product_id": str(product.id), "quantity": "2",
        "method_id": str(method.id), "reference": "TRX123",
        "proof_tmp": str(tmp_proof),
    }
    cb = FakeCallback("buy:confirm", user_id=659, bot=FakeBotSend())
    await buy_h.cb_buy_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    # The order-created reply has a DM Admin button for the buyer, with the
    # order details pre-filled in the message text.
    from urllib.parse import unquote  # noqa: PLC0415
    reply_markup = cb.message.edited[0][1]
    reply_buttons = [b for row in reply_markup.inline_keyboard for b in row]
    contact = [b for b in reply_buttons if b.url]
    assert contact and contact[0].url.startswith("https://t.me/abirhasan6738?text=")
    prefill = unquote(contact[0].url)
    assert "Order ID" in prefill and "PP-" in prefill
    assert "1,000.00" in prefill and "Pending" in prefill
    assert "Talk to Admin" in contact[0].text
    assert cb.bot.sent, "admin was not DM'd about the new order"
    chat_id, dm_text, markup = cb.bot.sent[0]
    assert "New buy order" in dm_text
    assert "PP-" in dm_text
    assert "buyer1" in dm_text
    assert "1,000.00 BDT" in dm_text  # total = 2 x 500
    assert "Status: Pending" in dm_text
    buttons = [b for row in markup.inline_keyboard for b in row]
    assert any(b.callback_data and b.callback_data.startswith("admin:ord:approve:") for b in buttons)
    dm = [b for b in buttons if b.url]
    assert dm and dm[0].text == "💬 DM Buyer"
    assert dm[0].url == "https://t.me/buyer1"
    # The screenshot was finalized to order_<id>.jpg and recorded on the order.
    from sqlalchemy import select as _select  # noqa: PLC0415
    from app.models import Order as _Order  # noqa: PLC0415
    created = (await session.execute(_select(_Order).where(_Order.user_id == user.id))).scalars().first()
    assert created is not None and created.payment_proof_path == f"order_{created.id}.jpg"
    assert (tmp_path / f"order_{created.id}.jpg").is_file()
    assert not tmp_proof.exists()


async def test_stale_sell_confirm_after_restart_replies_gracefully(session, session_factory, fake_state):
    # Buttons on old messages outlive the in-memory FSM state: after a bot
    # restart the state is empty, so Confirm must not crash with KeyError
    # and must tell the user to start again.
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    user = await make_user(session, telegram_id=656)
    cb = FakeCallback("sell:confirm", user_id=656)
    await sell_h.cb_sell_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "old session" in text
    assert "/start" in text


async def test_stale_buy_confirm_after_restart_replies_gracefully(session, session_factory, fake_state):
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    from tests.conftest import make_user  # noqa: PLC0415
    user = await make_user(session, telegram_id=657)
    cb = FakeCallback("buy:confirm", user_id=657)
    await buy_h.cb_buy_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = cb.message.edited[0][0]
    assert "old session" in text


async def test_errors_handler_accepts_error_event():
    from aiogram.types import ErrorEvent, Update  # noqa: PLC0415
    from app.bot import create_dispatcher  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    dp = create_dispatcher(session_factory=None, settings=get_settings())
    handler = next(iter(dp.errors.handlers))
    event = ErrorEvent(update=Update(update_id=1), exception=ValueError("boom"))
    assert await handler.callback(event) is True


async def test_all_dashboard_buttons_exist():
    from app.bot.keyboards import dashboard_keyboard  # noqa: PLC0415
    kb = dashboard_keyboard("en")
    callbacks = {b.callback_data for row in kb.inline_keyboard for b in row}
    # 16-item menu, owner order 30 Nov 19:46: ⭐ Star Sell button added.
    expected = {
        "menu:buy", "menu:sell", "menu:playpass_sell", "menu:coupon_sell",
        "menu:star_sell",
        "menu:free_items",
        "menu:wallet", "menu:orders", "menu:activity", "menu:txhistory",
        "menu:receipts", "menu:cancel", "menu:announcements", "menu:help",
        "menu:language", "menu:profile",
    }
    assert expected == callbacks
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert any(label == "🛒 Buy" for label in labels)
    assert not any("Payment Methods" in label for label in labels)
    assert not any("Quick Sell" in label for label in labels)
    assert any("PlayPass Offer Sell" in label for label in labels)
    assert any("🏷️ Discount Coupon Sell" in label for label in labels)
    assert any("⭐ Star Sell" in label for label in labels)


async def test_withdraw_amount_below_minimum_refused(session, session_factory, fake_state):
    """Minimum withdrawal 10 BDT (owner order 1 Dec 2026): 5 BDT is refused
    with a friendly message and the user stays in the amount step."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    fake_state.data = {"method_id": method.id}
    msg = FakeMessage(text="5", user_id=771)
    await wallet_h.withdraw_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert msg.sent and "Minimum withdrawal is 10 BDT" in msg.sent[0][0]
    assert "amount" not in fake_state.data


async def test_withdraw_amount_prompt_shows_number_warning(
    session, session_factory, fake_state,
):
    """Number-check warning (owner order 1 Dec 2026): after a valid amount
    the account prompt warns that money sent to a wrong number is lost
    (no saved number for this user, so the bot asks for one)."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    # Audit fix (4 Dec 2026): the amount step now checks the balance
    # up front, so fund the wallet first — an unfunded user is told
    # "not enough balance" before ever reaching the number prompt.
    dep = await payments_svc.create_deposit_request(
        session, user, method.id, "500", "REF771")
    await wallet_svc.approve_deposit(session, dep.id, admin_telegram_id=999)
    fake_state.data = {"method_id": method.id}
    msg = FakeMessage(text="80", user_id=771)
    await wallet_h.withdraw_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert msg.sent and "Double-check the number" in msg.sent[0][0]
    assert fake_state.data.get("amount") == "80"


async def test_withdraw_method_prompt_shows_time_notice_and_minimum(
    session, session_factory, fake_state,
):
    """Time notice 12–24h + minimum 10 BDT (owner order 1 Dec 2026): the
    amount prompt shows both before the user types anything."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    dep = await payments_svc.create_deposit_request(
        session, user, method.id, "100.00", "TXN77777"
    )
    await wallet_svc.approve_deposit(session, dep.id, admin_telegram_id=999)
    cb = FakeCallback(f"wd:m:{method.id}", user_id=771)
    await wallet_h.cb_withdraw_method(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited
    prompt = cb.message.edited[0][0]
    assert "12–24 hours" in prompt
    assert "Minimum: 10 BDT" in prompt


async def test_withdraw_account_shows_details_and_notifies_admin(
    session, session_factory, fake_state,
):
    """Withdraw details setup (owner order 1 Dec 2026): the user sees the
    account + 12–24h notice + number warning, and the admin gets a DM with
    the FULL details (user, amount, method, full account) + Approve/Reject."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text, reply_markup=None):
            self.sent.append((chat_id, text))

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    dep = await payments_svc.create_deposit_request(
        session, user, method.id, "100.00", "TXN77777"
    )
    await wallet_svc.approve_deposit(session, dep.id, admin_telegram_id=999)
    fake_state.data = {"method_id": method.id, "amount": "40.00"}
    msg = FakeMessage(text="01812345678", user_id=771)
    msg.bot = FakeBotSend()
    await wallet_h.withdraw_account(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert msg.sent
    reply = msg.sent[0][0]
    assert "01812345678" in reply
    assert "12–24 hours" in reply
    assert "cannot be returned" in reply
    assert msg.bot.sent, "admin was not notified about the withdrawal"
    admin_text = msg.bot.sent[0][1]
    assert "01812345678" in admin_text
    assert "40" in admin_text
    assert "Nagad" in admin_text
    assert "771" in admin_text or "wduser" in admin_text


async def test_wallet_setup_saves_payout_number(session, session_factory, fake_state):
    """One-time wallet setup (owner order 1 Dec 2026): the user saves
    their Nagad number once from the Wallet menu; it is stored per method."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    cb = FakeCallback(f"wsetup:m:{method.id}", user_id=771)
    await wallet_h.cb_wallet_setup_method(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited
    assert "01812345678" not in cb.message.edited[0][0]  # nothing saved yet
    assert "Double-check the number" in cb.message.edited[0][0]
    assert fake_state.state is wallet_h.WalletSetupStates.number
    msg = FakeMessage(text="01899999999", user_id=771)
    await wallet_h.msg_wallet_setup_number(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert msg.sent and "Saved!" in msg.sent[0][0]
    assert "01899999999" in msg.sent[0][0]
    saved = await payout_svc.get_account(session, user.id, method.id)
    assert saved is not None and saved.account_number == "01899999999"


async def test_wallet_setup_shows_saved_number(session, session_factory, fake_state):
    """Setup for a method that already has a number shows the saved one
    and lets the user type a new number to replace it."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "bKash", "01712345678")
    await payout_svc.set_account(session, user.id, method.id, "01711111111")
    cb = FakeCallback(f"wsetup:m:{method.id}", user_id=771)
    await wallet_h.cb_wallet_setup_method(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited
    assert "01711111111" in cb.message.edited[0][0]
    assert fake_state.state is wallet_h.WalletSetupStates.number


async def test_withdraw_uses_saved_number_without_asking(
    session, session_factory, fake_state,
):
    """Saved number (owner order 1 Dec 2026): after the amount, the bot
    shows the saved number with Confirm / Change — it never asks the user
    to type the number again. Confirming creates the request + admin DM."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from app.services import wallet as wallet_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    class FakeBotSend:
        def __init__(self):
            self.sent: list = []

        async def send_message(self, chat_id, text, reply_markup=None):
            self.sent.append((chat_id, text))

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    dep = await payments_svc.create_deposit_request(
        session, user, method.id, "100.00", "TXN77777"
    )
    await wallet_svc.approve_deposit(session, dep.id, admin_telegram_id=999)
    await payout_svc.set_account(session, user.id, method.id, "01812345678")
    fake_state.data = {"method_id": method.id}
    msg = FakeMessage(text="40", user_id=771)
    await wallet_h.withdraw_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert msg.sent
    assert "01812345678" in msg.sent[0][0]
    assert "Is this correct?" in msg.sent[0][0]
    assert fake_state.state is wallet_h.WithdrawStates.confirm_saved
    bot = FakeBotSend()
    cb = FakeCallback("wd:confirm_saved", user_id=771, bot=bot)
    await wallet_h.cb_withdraw_confirm_saved(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited
    assert "01812345678" in cb.message.edited[0][0]
    assert "Withdrawal request created" in cb.message.edited[0][0]
    assert bot.sent, "admin was not notified about the withdrawal"
    assert "01812345678" in bot.sent[0][1]


async def test_withdraw_change_number_goes_back_to_typing(
    session, session_factory, fake_state,
):
    """Saved number shown, user taps Change → the bot asks for the number
    (with the warning) and a later typed number replaces the saved one."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from tests.conftest import make_method, make_user  # noqa: PLC0415

    user = await make_user(session, telegram_id=771, username="wduser")
    method = await make_method(session, "Nagad", "01812345678")
    await payout_svc.set_account(session, user.id, method.id, "01812345678")
    fake_state.data = {"method_id": method.id, "amount": "40.00"}
    await fake_state.set_state(wallet_h.WithdrawStates.confirm_saved)
    cb = FakeCallback("wd:change_number", user_id=771)
    await wallet_h.cb_withdraw_change_number(cb, lang="en", state=fake_state)
    assert fake_state.state is wallet_h.WithdrawStates.account
    assert cb.message.edited
    assert "Send the account number" in cb.message.edited[0][0]
    assert "Double-check the number" in cb.message.edited[0][0]


def test_enter_payment_ref_themed_card_en_and_bn():
    """Send Money step (owner order 1 Dec 2026): the payment instruction
    is a themed card — Amount / Method / Number lines, then the steps:
    send the money, then BOTH the TrxID and a payment screenshot.
    Same text is used by the deposit and the buy flows."""
    from app.i18n import t  # noqa: PLC0415

    for lang in ("en", "bn"):
        text = t(
            "enter_payment_ref", lang,
            amount="100.00", method="bKash", account="01326630510",
        )
        assert "100.00" in text
        assert "bKash" in text
        assert "01326630510" in text
        assert "TrxID" in text
        assert "screenshot" in text.lower() or "স্ক্রিনশট" in text
        assert "────────────────" in text
    en = t("enter_payment_ref", "en", amount="100.00", method="bKash",
           account="01326630510")
    assert "💰 Amount: 100.00 BDT" in en
    assert "📱 Method: bKash" in en
    assert "🔢 Number: 01326630510" in en
    assert "Send the money to the number above" in en
    bn = t("enter_payment_ref", "bn", amount="100.00", method="bKash",
           account="01326630510")
    assert "💰 পরিমাণ: 100.00 BDT" in bn
    assert "📱 মাধ্যম: bKash" in bn
    assert "🔢 নম্বর: 01326630510" in bn
    assert "TrxID" in bn and "স্ক্রিনশট" in bn
