"""Audit fixes (4 Dec 2026, owner order: fix the bot's UI/message/
critical issues) — regression tests for the Buy/Sell audit batch.

Each test pins one fixed behaviour so it cannot silently regress:
duplicate-order scope, fee in the payment amount, confirm summaries,
stale-tap fallbacks, menu-level Back, coupon-proof keyboards, the
sell-confirm state guard, custom-amount prompts, estimate detail,
and unset-rate countries hidden from the sell list.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.bot.handlers.buy import BuyStates
from app.bot.handlers.free_items import FreeAccountStates
from app.bot.handlers.sell import SellStates
from app.models import Order
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import products as products_svc
from app.services import users as users_svc
from tests.conftest import make_buy_product, make_method, make_sell_product, make_user
from tests.test_bot_handlers import FakeCallback, FakeMessage, fake_state  # noqa: F401  (fixture reuse)
from tests.test_payment_proofs import FakeBotMedia, _fake_photo


async def test_duplicate_same_qty_different_product_allowed(session):
    """Audit fix: the duplicate check ignored product_id — a pending
    buy of qty 2 (USA) blocked a buy of qty 2 for ANY other product,
    and a pending USA 10-unit sell blocked a UK 10-unit sell."""
    user = await make_user(session, 7201)
    usa = await make_buy_product(session, "USA Pack", "10.00")
    uk = await make_buy_product(session, "UK Pack", "10.00")
    method = await make_method(session)
    await orders_svc.create_buy_order(session, user, usa.id, "5", method.id, "REF1")
    second = await orders_svc.create_buy_order(session, user, uk.id, "5", method.id, "REF2")
    assert second.status == "pending"
    # Same product + same qty is still blocked.
    with pytest.raises(orders_svc.DuplicateOrderError):
        await orders_svc.create_buy_order(session, user, usa.id, "5", method.id, "REF3")


async def test_duplicate_sell_same_qty_different_country_allowed(session):
    user = await make_user(session, 7202)
    usa = await make_sell_product(session, "play_credit", "60.00")
    usa.name = "🇺🇸 USA Play Credit"
    uk = await products_svc.create_product(session, "🇬🇧 UK Play Credit", "play_credit")
    await products_svc.set_price(session, uk.id, sell_rate="55.00")
    await session.commit()
    await orders_svc.create_sell_order(session, user, "play_credit", "10", product_id=usa.id)
    second = await orders_svc.create_sell_order(
        session, user, "play_credit", "10", product_id=uk.id,
    )
    assert second.status == "pending"


async def test_buy_method_amount_includes_fee(session, session_factory, fake_state):
    """Audit fix: the method picker promises 'To pay: total + fee'
    but the Send Money card asked for the fee-less total."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415

    user = await make_user(session, 7203)
    product = await make_buy_product(session, "Pack", "50.00")
    method = await make_method(session)
    await admin_svc.set_setting(session, "fee_bdt", "5", "test fee")
    await fake_state.update_data(
        product_id=product.id, product_name=product.name,
        quantity="2", unit_price="50.00", fee="5", is_accounts=False,
    )
    await fake_state.set_state(BuyStates.method)
    cb = FakeCallback(f"buy:m:{method.id}", user_id=7203)
    await buy_h.cb_buy_method(cb, lang="en", session_factory=session_factory, state=fake_state)
    assert "105.00" in cb.message.edited[0][0]  # 2 x 50 + 5 fee


async def test_buy_summary_shows_product_and_method(
    session, session_factory, fake_state, tmp_path, monkeypatch,
):
    """Audit fix: the confirm summary showed quantity/total/TrxID
    but no product and no payment method — the help text promises
    'product, quantity, total and TrxID'."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415
    from app.services import proofs as proofs_svc  # noqa: PLC0415

    user = await make_user(session, 7204)
    monkeypatch.setattr(proofs_svc, "proof_dir", lambda: tmp_path)
    await fake_state.update_data(
        product_id=1, product_name="🇺🇸 USA Play Points Account",
        method_name="bKash", quantity="2", unit_price="50.00", fee="0",
        reference="AB12CD34EF", is_accounts=True,
    )
    await fake_state.set_state(BuyStates.screenshot)
    msg = FakeMessage(user_id=7204)
    msg.photo = [_fake_photo("uniqS")]
    msg.bot = FakeBotMedia()
    await buy_h.buy_screenshot(msg, lang="en", state=fake_state)
    text = msg.sent[-1][0]
    assert "🇺🇸 USA Play Points Account" in text
    assert "bKash" in text


async def test_stale_buy_taps_are_answered(fake_state):
    """Audit fix: stale quantity/method taps matched no handler and
    left a spinner that never ended."""
    from app.bot.handlers import buy as buy_h  # noqa: PLC0415

    cb = FakeCallback("buy:qty:5", user_id=7205)
    await buy_h.cb_buy_quantity_stale(cb, lang="en")
    assert "old session" in cb.answered[0][0]
    cb = FakeCallback("buy:m:1", user_id=7205)
    await buy_h.cb_buy_method_stale(cb, lang="en")
    assert "old session" in cb.answered[0][0]


async def test_back_returns_to_flow_menu(session, session_factory, fake_state):
    """Audit fix: Back was byte-for-byte Home — a mid-buy Back wiped
    the flow and dumped the user on the dashboard. Back now returns
    to the current flow's menu; no state goes to the dashboard."""
    from app.bot.handlers import start as start_h  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 7206, "backer", "Backer")
    # Mid-buy -> buy menu (guide for a first-time buyer).
    await fake_state.set_state(BuyStates.quantity)
    cb = FakeCallback("nav:back", user_id=7206)
    await start_h.cb_back(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "a few easy steps" in cb.message.edited[0][0]
    # Mid-sell -> sell menu.
    await fake_state.set_state(SellStates.quantity)
    cb = FakeCallback("nav:back", user_id=7206)
    await start_h.cb_back(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "Choose what to sell" in cb.message.edited[0][0]
    # Mid-free-flow -> Free Items menu.
    await fake_state.set_state(FreeAccountStates.email)
    cb = FakeCallback("nav:back", user_id=7206)
    await start_h.cb_back(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "Choose a free item" in cb.message.edited[0][0]
    # No flow state -> dashboard, as before.
    cb = FakeCallback("nav:back", user_id=7206)
    await start_h.cb_back(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited  # dashboard rendered


async def test_sell_confirm_ignored_in_gpa_state(session, session_factory, fake_state):
    """Audit fix: sell:confirm has no StateFilter, so a Confirm tap
    on an OLD message while already in the coupon proof flow re-ran
    the coupon branch and sent a duplicate GPA ask."""
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415

    user = await make_user(session, 7207)
    product = await make_sell_product(session, "coupon", "45.00")
    await fake_state.update_data(
        category="coupon", quantity="1", product_id=str(product.id),
        payout="45", fee="0",
    )
    await fake_state.set_state(SellStates.gpa_id)
    cb = FakeCallback("sell:confirm", user_id=7207)
    await sell_h.cb_sell_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert cb.message.edited == []  # no duplicate GPA ask
    assert fake_state.state == SellStates.gpa_id  # still in the flow


async def test_custom_amount_star_invalid_shows_star_prompt_with_range(
    session, session_factory, fake_state,
):
    """Audit fix: the invalid-input reply always showed the POINTS
    prompt, even for stars — and never stated the valid range."""
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415

    user = await make_user(session, 7208)
    await fake_state.update_data(
        product_id="1", product_kind="star", min_qty="1", max_qty="100000",
    )
    await fake_state.set_state(SellStates.custom_amount)
    msg = FakeMessage(text="not-a-number", user_id=7208)
    await sell_h.sell_custom_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    text = msg.sent[-1][0]
    assert "stars" in text.lower()
    assert "points" not in text.lower()
    assert "100,000" in text  # the valid range is stated


async def test_sell_estimate_shows_product_and_quantity(session, session_factory, fake_state):
    """Audit fix: the estimate showed payout + rate but not WHICH
    product or quantity the user was about to confirm."""
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415

    await make_user(session, 7209)
    await fake_state.update_data(
        product_name="🇺🇸 USA Play Credit", rate="60",
        min_qty="1", max_qty="1000",
    )
    await fake_state.set_state(SellStates.quantity)
    msg = FakeMessage(text="10", user_id=7209)
    await sell_h.sell_quantity(
        msg, lang="en", state=fake_state, session_factory=session_factory,
    )
    text = msg.sent[-1][0]
    assert "🇺🇸 USA Play Credit" in text
    assert "10" in text
    assert "600.00" in text  # 10 x 60 payout


async def test_play_credit_unset_rate_country_hidden(session, session_factory, fake_state):
    """Audit fix: Japan/Hong Kong/Saudi Arabia (sell_rate UNSET)
    were tappable dead ends — the tap only ever showed generic
    `not_configured`. They are dropped from the list; the rate is
    shown on the buttons that remain."""
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415

    usa = await products_svc.create_product(session, "🇺🇸 USA Play Credit", "play_credit")
    await products_svc.set_price(session, usa.id, sell_rate="60.00")
    await products_svc.create_product(session, "🇯🇵 Japan Play Credit", "play_credit")
    await session.commit()
    cb = FakeCallback("sell:cat:play_credit", user_id=7210)
    await sell_h.cb_sell_category(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    labels = [b.text for row in cb.message.edited[0][1].inline_keyboard for b in row]
    assert any("USA" in label and "60" in label for label in labels)
    assert not any("Japan" in label for label in labels)


async def test_coupon_screenshot_ask_has_keyboard(session, session_factory, fake_state):
    """Audit fix: the coupon screenshot ask had no keyboard — no
    Back, no Home, no exit at all (only /start got the user out)."""
    from app.bot.handlers import sell as sell_h  # noqa: PLC0415

    user = await make_user(session, 7211)
    coupon = await products_svc.create_product(session, "$1 Coupon", "coupon")
    await products_svc.set_price(session, coupon.id, sell_rate="45.00", min_qty="1", max_qty="1")
    await session.commit()
    cb = FakeCallback(f"sell:prod:{coupon.id}", user_id=7211)
    await sell_h.cb_sell_product(
        cb, lang="en", session_factory=session_factory, state=fake_state,
    )
    cb = FakeCallback("sell:confirm", user_id=7211)
    await sell_h.cb_sell_confirm(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert fake_state.state == SellStates.gpa_id
    msg = FakeMessage(text="GPA.3319-7263-7600-09485", user_id=7211)
    await sell_h.msg_sell_gpa_id(
        msg, lang="en", state=fake_state, session_factory=session_factory,
    )
    assert fake_state.state == SellStates.screenshot
    text, keyboard = msg.sent[-1]
    assert "screenshot" in text.lower()
    assert keyboard is not None  # Back/Home attached
    callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row]
    assert "nav:back" in callbacks
    assert "nav:home" in callbacks


def test_duplicate_warning_no_longer_promises_correction():
    """Audit fix (wording, not behaviour): the warning said 'send
    the correct one now' — but the flow had already advanced to the
    screenshot step, so a corrected TrxID got 'send a screenshot'.
    The warning now points at Back instead. Behaviour stays
    warn-and-proceed (a rejected order's TrxID may legitimately be
    retried — the admin decides at approval)."""
    from app.i18n import t  # noqa: PLC0415

    text = t("duplicate_reference_warning", "en")
    assert "Back" in text
    assert "send the correct one now" not in text


# ============================================================ B + C batch
# (wallet/withdraw/orders/start/join/admin + dashboard/i18n/
#  scheduler/group-posts/free second pass — audit 4 Dec 2026)

async def test_verify_join_applies_pending_referral(monkeypatch, session, session_factory, fake_state):
    """Audit fix (B#2): /start ref_<id> hit the join gate first and
    returned before the referral block — every referred user lost
    their referrer. The payload is stashed and applied on Verify."""
    from app.bot.handlers import join as join_h  # noqa: PLC0415
    from app.config import get_settings  # noqa: PLC0415
    from tests.test_bot_handlers import FakeBot  # noqa: PLC0415

    monkeypatch.setenv("FORCE_JOIN_CHAT_IDS", "-1006095775950,-5362892194")
    get_settings.cache_clear()
    try:
        referrer, _ = await users_svc.get_or_create_user(session, 7301, "referrer", "Referrer")
        user, _ = await users_svc.get_or_create_user(session, 7302, "referred", "Referred")
        await fake_state.update_data(pending_referrer_id=7301)
        bot = FakeBot({-1006095775950: "member", -5362892194: "member"})
        cb = FakeCallback("join:verify", user_id=7302, bot=bot)
        await join_h.cb_verify_join(
            cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
        )
        await session.refresh(user)
        assert user.join_verified is True
        assert user.referrer_id == referrer.id
    finally:
        get_settings.cache_clear()


async def test_apply_referral_never_overwrites_or_self_refers(session):
    referrer, _ = await users_svc.get_or_create_user(session, 7303, "ref3", "Ref3")
    user, _ = await users_svc.get_or_create_user(session, 7304, "u4", "U4")
    assert await users_svc.apply_referral(session, 7304, 7303) is True
    assert await users_svc.apply_referral(session, 7304, 7303) is False  # already set
    assert await users_svc.apply_referral(session, 7304, 7304) is False  # self
    await session.refresh(user)
    assert user.referrer_id == referrer.id


async def test_payout_number_validation(session):
    """Audit fix (B#5): any 5–32 characters were accepted as the
    payout number, so 'abcde' could be saved and the admin told to
    send money to it."""
    from app.services import payout_accounts as payout_svc  # noqa: PLC0415
    from app.security import ValidationError  # noqa: PLC0415

    user = await make_user(session, 7305)
    bkash = await make_method(session, "bKash", "01712345678")
    nagad = await make_method(session, "Nagad Personal", "01812345678")
    rocket = await make_method(session, "Rocket", "019123456789")
    bank = await make_method(session, "Bank Transfer", "1234567890")
    # Valid numbers save fine.
    await payout_svc.set_account(session, user.id, bkash.id, "01712345678")
    await payout_svc.set_account(session, user.id, rocket.id, "019123456789")
    await payout_svc.set_account(session, user.id, bank.id, "ACC-12345")
    # Invalid ones are rejected.
    for method_id, bad in ((bkash.id, "abcde"), (bkash.id, "0171234567"),
                           (bkash.id, "02712345678"), (nagad.id, "018123456789"),
                           (rocket.id, "01912345678")):
        with pytest.raises(ValidationError):
            await payout_svc.set_account(session, user.id, method_id, bad)


async def test_withdraw_amount_insufficient_checked_early(session, session_factory, fake_state):
    """Audit fix (B#15): the balance was only checked inside the
    withdrawal creation — AFTER the user typed the amount AND the
    account number. Now it fails fast at the amount step."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415

    user = await make_user(session, 7306)
    method = await make_method(session, "bKash", "01712345678")
    await fake_state.update_data(method_id=method.id)
    await fake_state.set_state(wallet_h.WithdrawStates.amount)
    msg = FakeMessage(text="80", user_id=7306)
    await wallet_h.withdraw_amount(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "Not enough balance" in msg.sent[0][0]
    assert "amount" not in fake_state.data  # still in the amount step


async def test_deposit_reference_ask_has_keyboard(session, session_factory, fake_state):
    """Audit fix (B#17): the deposit reference + screenshot asks had
    no keyboard — no Back, no Home, only /start got the user out."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415

    await make_user(session, 7307)
    method = await make_method(session, "bKash", "01712345678")
    await fake_state.update_data(method_id=method.id)
    await fake_state.set_state(wallet_h.DepositStates.amount)
    msg = FakeMessage(text="100", user_id=7307)
    await wallet_h.deposit_amount(
        msg, lang="en", state=fake_state, session_factory=session_factory,
    )
    text, keyboard = msg.sent[-1]
    assert "TrxID" in text
    assert keyboard is not None  # Back/Home attached
    callbacks = [b.callback_data for row in keyboard.inline_keyboard for b in row]
    assert "nav:back" in callbacks


async def test_support_subject_non_text_reprompts(session_factory, fake_state):
    """Audit fix (B#6): a photo/sticker in the ticket subject crashed
    on message.text.strip() (None) and left the user stuck in state
    with no reply."""
    from app.bot.handlers import dashboard as dash_h  # noqa: PLC0415

    await fake_state.set_state(dash_h.SupportStates.subject)
    msg = FakeMessage(text=None, user_id=7308)
    await dash_h.support_subject(msg, lang="en", state=fake_state)
    assert fake_state.state == dash_h.SupportStates.subject  # still waiting
    assert "subject" in msg.sent[-1][0].lower()
    assert msg.sent[-1][1] is not None  # Back/Home attached


async def test_txhistory_shows_direction_arrows(session, session_factory):
    """Audit fix (B#20): history lines showed a positive amount with
    no direction — money IN is ⬇️, OUT is ⬆️ (the wallet's own
    convention everywhere else)."""
    from app.bot.handlers import dashboard as dash_h  # noqa: PLC0415
    from app.models import Transaction  # noqa: PLC0415

    user = await make_user(session, 7309)
    session.add_all([
        Transaction(transaction_id="TXN-IN-1", user_id=user.id, kind="deposit",
                    amount=500, status="completed"),
        Transaction(transaction_id="TXN-OUT-1", user_id=user.id, kind="buy",
                    amount=100, status="completed"),
    ])
    await session.commit()
    cb = FakeCallback("menu:txhistory", user_id=7309)
    await dash_h.cb_txhistory(cb, db_user=user, lang="en", session_factory=session_factory)
    text = cb.message.edited[0][0]
    assert "⬇️ TXN-IN-1" in text
    assert "⬆️ TXN-OUT-1" in text


async def test_admin_user_detail_denied_for_non_admin(session, session_factory):
    """Audit fix (B#4): six admin view handlers had no permission
    check — anyone could open another user's balance, order, deposit,
    withdrawal (full payout number), free account (email+password)
    or export full CSVs."""
    from app.bot.handlers import admin as admin_h  # noqa: PLC0415

    victim = await make_user(session, 7310)
    intruder = await make_user(session, 7311)
    cb = FakeCallback(f"admin:user:{victim.id}", user_id=7311)
    await admin_h.cb_admin_user_detail(cb, lang="en", session_factory=session_factory)
    assert cb.message.edited, "non-admin must get a denial, not the detail"
    assert "admin" in cb.message.edited[0][0].lower()


async def test_cancellation_request_dms_admin(session, session_factory, fake_state):
    """Audit fix (B#9): cancellation requests were invisible to every
    admin — no DM, no panel entry — even though the user was told
    'the admin will review it'."""
    from app.bot.handlers import orders as orders_h  # noqa: PLC0415
    from tests.test_admin_notifications import _seed_db_admin  # noqa: PLC0415
    from tests.test_payment_proofs import _FakeBot  # noqa: PLC0415

    user = await make_user(session, 7312)
    admin_user = await _seed_db_admin(session)  # telegram 6247366864
    product = await make_buy_product(session, "Pack", "10.00")
    method = await make_method(session)
    order = await orders_svc.create_buy_order(
        session, user, product.id, "1", method.id, "REFC1")
    await fake_state.update_data(order_id=order.id)
    await fake_state.set_state(orders_h.CancelStates.reason)
    bot = _FakeBot()
    msg = FakeMessage(text="Too slow, please cancel", user_id=7312)
    msg.bot = bot
    await orders_h.cancel_reason(
        msg, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert any(
        chat_id == admin_user.telegram_id and order.order_number in text
        and "Too slow" in text
        for chat_id, text in bot.sent
    ), "admin DM with order + reason expected"


async def test_daily_report_uses_dhaka_day(session):
    """Audit fix (C#6): the daily report windowed a UTC day, so
    activity from 00:00–05:59 Dhaka counted in the wrong day — and
    the `<= 23:59:59` end dropped the last second of the day."""
    from datetime import datetime  # noqa: PLC0415
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    from app.models import Order  # noqa: PLC0415
    from app.services import reports as reports_svc  # noqa: PLC0415

    user = await make_user(session, 7313)
    # 02:00 Dhaka on 4 Dec = 20:00 UTC on 3 Dec (naive UTC in SQLite).
    session.add(Order(
        order_number="DHK-1", user_id=user.id, kind="buy",
        quantity=1, total_amount=100, status="completed",
        created_at=datetime(2026, 12, 3, 20, 0),
    ))
    await session.commit()
    dhaka = ZoneInfo("Asia/Dhaka")
    dec4 = await reports_svc.daily_report(session, datetime(2026, 12, 4, tzinfo=dhaka))
    assert dec4["orders"] == 1
    assert dec4["date"] == "2026-12-04"
    dec3 = await reports_svc.daily_report(session, datetime(2026, 12, 3, tzinfo=dhaka))
    assert dec3["orders"] == 0


async def test_weekly_totals_marker_only_on_success(session_factory, tmp_path):
    """Audit fix (C#5): the weekly marker was set even when the group
    send failed — the whole week was lost with no retry. A failed
    send leaves the marker unset so Monday's catch-up retries it."""
    from datetime import datetime  # noqa: PLC0415
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    from app.services import scheduler as scheduler_svc  # noqa: PLC0415
    from tests.test_payment_proofs import _FakeBot, _FailingBot  # noqa: PLC0415
    from tests.test_scheduler import _at, _mark_done, _settings  # noqa: PLC0415

    dhaka = ZoneInfo("Asia/Dhaka")
    settings = _settings()
    sunday = datetime(2026, 12, 6, tzinfo=dhaka)  # a Sunday
    await _mark_done(session_factory,
                     scheduler_last_daily_report="2026-12-06",
                     scheduler_last_birthday="2026-12-06")
    ran = await scheduler_svc.tick_once(
        _FailingBot(), session_factory, settings, _at(sunday, 21, 5))
    assert "weekly_totals" not in ran
    async with session_factory() as s:
        from app.services import admin as admin_svc  # noqa: PLC0415

        assert await admin_svc.get_setting(s, "scheduler_last_weekly", "") == ""
    ran = await scheduler_svc.tick_once(
        _FakeBot(), session_factory, settings, _at(sunday, 21, 6))
    assert "weekly_totals" in ran


async def test_stale_wallet_taps_are_answered():
    """Audit fix (B#10): after a restart the state-guarded wallet
    buttons matched no handler and spun forever. The fallbacks
    answer 'old session' instead."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415

    cb = FakeCallback("dep:m:1", user_id=7314)
    await wallet_h.cb_deposit_method_stale(cb, lang="en")
    assert "old session" in cb.answered[0][0]
    cb = FakeCallback("wd:confirm_saved", user_id=7314)
    await wallet_h.cb_withdraw_confirm_saved_stale(cb, lang="en")
    assert "old session" in cb.answered[0][0]


async def test_back_from_deposit_goes_to_wallet(session, session_factory, fake_state):
    """Audit fix (B#10 second pass): Back from a deposit/withdraw/
    setup step returns to the Wallet menu, not the dashboard."""
    from app.bot.handlers import start as start_h  # noqa: PLC0415
    from app.bot.handlers.wallet import DepositStates  # noqa: PLC0415

    user, _ = await users_svc.get_or_create_user(session, 7315, "backer2", "Backer2")
    user.join_verified = True
    await session.commit()
    await fake_state.set_state(DepositStates.amount)
    cb = FakeCallback("nav:back", user_id=7315)
    await start_h.cb_back(
        cb, db_user=user, lang="en", session_factory=session_factory, state=fake_state,
    )
    assert "Wallet" in cb.message.edited[0][0]


def test_buy_step_label_english_is_english():
    """Audit fix (C#3): the English step label was written in Bengali
    ('ধাপ 2/5' for English users)."""
    from app.i18n import t  # noqa: PLC0415

    assert t("buy_step_label", "en", n=2, total=5) == "Step 2/5"
    assert t("buy_step_label", "bn", n=2, total=5) == "ধাপ 2/5"


def test_free_attempt_used_bangla_past_tense():
    """Audit fix (C#4): 'করছেন' is present continuous ('you are
    doing') — the message must say the attempt was already used."""
    from app.i18n import t  # noqa: PLC0415

    assert "করেছেন" in t("free_attempt_used", "bn")
    assert "করছেন" not in t("free_attempt_used", "bn")


async def test_deposit_minimum_rejected_at_amount_step(session, session_factory, fake_state):
    """Owner order 4 Dec 2026: minimum deposit 10 BDT (matches the
    withdrawal minimum). Below-minimum amounts fail fast at the amount
    step with a friendly message — the user stays in the amount step
    and nothing is stored."""
    from app.bot.handlers import wallet as wallet_h  # noqa: PLC0415

    await make_user(session, 7401)
    method = await make_method(session, "bKash", "01712345678")
    await fake_state.update_data(method_id=method.id)
    await fake_state.set_state(wallet_h.DepositStates.amount)
    msg = FakeMessage(text="5", user_id=7401)
    await wallet_h.deposit_amount(
        msg, lang="en", state=fake_state, session_factory=session_factory,
    )
    assert "Minimum deposit is 10 BDT" in msg.sent[0][0]
    assert "amount" not in fake_state.data  # still in the amount step
    assert fake_state.state == wallet_h.DepositStates.amount


async def test_deposit_minimum_rejected_at_service(session):
    """Owner order 4 Dec 2026: the service layer enforces the 10 BDT
    minimum too, so no path can create a sub-minimum deposit. Exactly
    10 BDT is accepted."""
    from app.security import ValidationError  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415

    user = await make_user(session, 7402)
    method = await make_method(session, "bKash", "01712345678")
    with pytest.raises(ValidationError, match="minimum deposit is 10 BDT"):
        await payments_svc.create_deposit_request(
            session, user, method.id, "5", "LOWREF01")
    deposit = await payments_svc.create_deposit_request(
        session, user, method.id, "10", "OKREF001")
    assert deposit.status == "pending"
