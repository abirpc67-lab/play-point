"""PLAY POINT — Buy Play Points flow.

package -> quantity -> [email + password for accounts] -> payment method
-> reference -> screenshot -> confirm -> order.
Prices come from the admin-configured product prices; nothing is hard-coded.

Guided buy (owner order 2 Dec 2026): new/confused users get a first-time
3-step guide, tap-to-pick quantity buttons, a step number + one-line
explanation on every step, and a 🆘 help button on every step that also
lets them talk to the admin. Play Points Accounts also collect the
buyer's Google email now (the old flow said "own email required" but
never actually asked for it).

Urgent fix (owner order 3 Dec 2026, ~21:12): accounts also ask for the
Google account password right after the email — without it the admin
could never log in to enable Play Points. The password message is
deleted from the chat right after saving (same as the free flow).
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.bot.handlers.wallet import last_method_id as wallet_last_method
from app.bot.handlers.common import (
    answer_or_edit,
    notify_admins_with_photo,
    user_dm_url,
)
from app.bot.keyboards import (
    admin_order_keyboard,
    back_home_keyboard,
    buy_category_keyboard,
    buy_guide_keyboard,
    buy_help_keyboard,
    buy_quantity_keyboard,
    buy_step_keyboard,
    confirm_cancel_keyboard,
    home_keyboard,
    order_created_keyboard,
    package_keyboard,
    payment_method_keyboard,
)
from app.i18n import t
from app.models import Category, Order, PaymentMethod, Product
from app.security import ValidationError, is_valid_email
from app.services import admin as admin_svc
from app.services import free_accounts as free_acct_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import proofs as proofs_svc
from app.services import users as users_svc
from app.utils import is_valid_quantity, money_str, qty_str

router = Router()

# Guided-buy steps, in order. "email" and "password" exist only for
# Play Points Accounts, so accounts have 8 steps and everything else
# has 6.
_BUY_STEPS = ["package", "quantity", "email", "password", "method", "reference", "screenshot", "confirm"]
_BUY_HELP_STEPS = frozenset(_BUY_STEPS)
_QUICK_QUANTITIES = (1, 2, 3, 5, 10)


class BuyStates(StatesGroup):
    quantity = State()
    email = State()
    password = State()
    method = State()
    reference = State()
    screenshot = State()


def _is_accounts_category(category: Category | None) -> bool:
    # Play Points Accounts (owner order 30 Nov 20:12): buyers must use
    # their own email — shown on the country list and the package screen.
    return category is not None and category.name == "👤 Play Points Accounts"


def _step_prefix(lang: str, step: str, is_accounts: bool) -> str:
    """'ধাপ 2/7' — step number within this user's actual flow."""
    steps = [s for s in _BUY_STEPS if s not in ("email", "password") or is_accounts]
    return t("buy_step_label", lang, n=steps.index(step) + 1, total=len(steps))


async def _show_buy_categories(target, lang: str, session_factory) -> None:
    async with session_factory() as session:
        categories = await products_svc.list_categories(session, kind="buy")
    if not categories:
        await answer_or_edit(target, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        target, t("choose_buy_category", lang), buy_category_keyboard(lang, categories)
    )


@router.callback_query(F.data == "menu:buy")
async def cb_buy_menu(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    # Dropping out of a buy flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    # Guided buy: first-time buyers see the 3-step guide card first.
    # Returning buyers (flag set when they tap Got it) go straight to
    # the categories.
    guide_seen = False
    async with session_factory() as session:
        user = await users_svc.get_user_by_telegram(session, callback.from_user.id)
        guide_seen = bool(user and user.buy_guide_seen)
    if not guide_seen:
        await answer_or_edit(callback, t("buy_guide", lang), buy_guide_keyboard(lang))
        return
    await _show_buy_categories(callback, lang, session_factory)


@router.callback_query(F.data == "buy:guide:ok")
async def cb_buy_guide_ok(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    async with session_factory() as session:
        user = await users_svc.get_user_by_telegram(session, callback.from_user.id)
        if user is not None:
            await users_svc.mark_buy_guide_seen(session, user)
    await _show_buy_categories(callback, lang, session_factory)


@router.callback_query(F.data.startswith("buy:help:"))
async def cb_buy_help(callback: CallbackQuery, lang: str):
    """🆘 on any buy step: that step's simple help + a Contact Admin
    button (pre-filled message naming the stuck step). The buy flow
    state is untouched, so the user just continues after reading."""
    step = callback.data.split(":")[2]
    if step not in _BUY_HELP_STEPS:
        step = "package"
    await callback.message.answer(
        t("buy_help_intro", lang, help=t(f"buy_help_{step}", lang)),
        reply_markup=buy_help_keyboard(lang, step),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("buy:cat:"))
async def cb_buy_category(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    category_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        category = await session.get(Category, category_id)
        products = await products_svc.list_products(session, kind="buy")
        priced = []
        prices = {}
        for p in products:
            if p.category_id != category_id:
                continue
            price = await products_svc.get_active_price(session, p.id)
            if price is not None and price.buy_price is not None:
                priced.append(p)
                prices[p.id] = price.buy_price
    if not priced:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    is_accounts = _is_accounts_category(category)
    title = _step_prefix(lang, "package", is_accounts) + "\n\n" + t("choose_package", lang)
    if is_accounts:
        title += "\n" + t("buy_accounts_email_note", lang)
    title += "\n\n" + t("buy_help_package", lang)
    await answer_or_edit(
        callback, title, package_keyboard(lang, priced, help_step="package", prices=prices)
    )


@router.callback_query(F.data.startswith("buy:pkg:"))
async def cb_buy_package(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    product_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        product = await session.get(Product, product_id)
        price = await products_svc.get_active_price(session, product_id)
        category = None
        if product is not None and product.category_id is not None:
            category = await session.get(Category, product.category_id)
    if product is None or price is None or price.buy_price is None:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    is_accounts = _is_accounts_category(category)
    await state.update_data(
        product_id=product_id,
        product_name=product.name,
        unit_price=str(price.buy_price),
        min_qty=str(price.min_qty),
        max_qty=str(price.max_qty),
        is_accounts=is_accounts,
    )
    await state.set_state(BuyStates.quantity)
    quantities = [
        q for q in _QUICK_QUANTITIES
        if Decimal(q) >= price.min_qty and Decimal(q) <= price.max_qty
    ]
    text = _step_prefix(lang, "quantity", is_accounts) + "\n\n"
    text += f"📦 {product.name}\n"
    if is_accounts:
        text += t("buy_accounts_email_note", lang) + "\n"
    text += t("enter_quantity", lang, min_q=qty_str(price.min_qty), max_q=qty_str(price.max_qty))
    text += "\n\n" + t("buy_help_quantity", lang)
    await answer_or_edit(callback, text, buy_quantity_keyboard(lang, quantities))


async def _after_quantity(target, db_user, lang: str, state: FSMContext, session_factory) -> None:
    """Quantity is set (typed or tapped). Accounts ask for the buyer's
    Google email next; everything else goes straight to payment."""
    data = await state.get_data()
    if data.get("is_accounts"):
        await state.set_state(BuyStates.email)
        text = (_step_prefix(lang, "email", True) + "\n\n"
                + t("buy_ask_email", lang) + "\n\n" + t("buy_help_email", lang))
        await answer_or_edit(target, text, buy_step_keyboard(lang, "email"))
        return
    await _show_method_picker(target, db_user, lang, state, session_factory)


async def _show_method_picker(target, db_user, lang: str, state: FSMContext, session_factory) -> None:
    data = await state.get_data()
    is_accounts = bool(data.get("is_accounts"))
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
        fee = await admin_svc.get_fee(session)
        last = await wallet_last_method(session, db_user.id)
    if not methods:
        await state.clear()
        await answer_or_edit(target, t("not_configured", lang), home_keyboard(lang))
        return
    await state.set_state(BuyStates.method)
    total = Decimal(data["quantity"]) * Decimal(data["unit_price"])
    await state.update_data(fee=str(fee))
    total_text = f"💰 Total: {money_str(total)} BDT"
    if fee > 0:
        total_text += f"\n🧾 Fee: {money_str(fee)} BDT\n💰 To pay: {money_str(total + fee)} BDT"
    text = (_step_prefix(lang, "method", is_accounts) + "\n\n" + total_text + "\n\n"
            + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:")
            + "\n\n" + t("buy_help_method", lang))
    await answer_or_edit(
        target, text,
        payment_method_keyboard(lang, methods, "buy", last, help_step="method"),
    )


@router.callback_query(F.data.startswith("buy:qty:"), StateFilter(BuyStates.quantity))
async def cb_buy_quantity(
    callback: CallbackQuery, db_user, lang: str, state: FSMContext, session_factory,
):
    """Tap-to-pick quantity — same validation as typing, then the same
    next step. An out-of-range tap (stale buttons) is refused."""
    data = await state.get_data()
    quantity = is_valid_quantity(callback.data.split(":")[2])
    if (
        quantity is None
        or quantity < Decimal(data["min_qty"])
        or quantity > Decimal(data["max_qty"])
    ):
        await callback.answer(t("invalid_quantity", lang), show_alert=True)
        return
    await state.update_data(quantity=str(quantity))
    await _after_quantity(callback, db_user, lang, state, session_factory)


@router.message(BuyStates.quantity)
async def buy_quantity(message: Message, db_user, lang: str, state: FSMContext, session_factory):
    data = await state.get_data()
    quantity = is_valid_quantity(message.text or "")
    if quantity is None:
        await message.answer(t("invalid_quantity", lang))
        return
    if quantity < Decimal(data["min_qty"]) or quantity > Decimal(data["max_qty"]):
        await message.answer(
            t("enter_quantity", lang, min_q=qty_str(data["min_qty"]), max_q=qty_str(data["max_qty"]))
        )
        return
    await state.update_data(quantity=str(quantity))
    await _after_quantity(message, db_user, lang, state, session_factory)


@router.message(BuyStates.email)
async def buy_email(message: Message, db_user, lang: str, state: FSMContext, session_factory):
    """Accounts only: the Google email the account goes to. The old
    flow said 'own email required' but never asked for it — the admin
    had to chase the buyer afterwards."""
    email = (message.text or "").strip()
    if not is_valid_email(email):
        await message.answer(t("free_pp_invalid_email", lang))
        return
    await state.update_data(buyer_email=email)
    # Urgent fix (owner order 3 Dec 2026, ~21:12): ask for the Google
    # account password next — without it the admin can never log in to
    # enable Play Points.
    await state.set_state(BuyStates.password)
    text = (_step_prefix(lang, "password", True) + "\n\n"
            + t("buy_ask_password", lang) + "\n\n" + t("buy_help_password", lang))
    await message.answer(text, reply_markup=buy_step_keyboard(lang, "password"))


@router.message(BuyStates.password)
async def buy_password(message: Message, db_user, lang: str, state: FSMContext, session_factory):
    """Accounts only: the password of the same Google account. The
    message is deleted from the chat right after saving (same as the
    free flow) — the password is shown only to admins."""
    password = (message.text or "").strip()
    if not password:
        await message.answer(t("buy_ask_password", lang))
        return
    try:
        await message.delete()
    except Exception:
        pass
    await state.update_data(buyer_password=password)
    await _show_method_picker(message, db_user, lang, state, session_factory)


@router.callback_query(F.data.startswith("buy:m:"), StateFilter(BuyStates.method))
async def cb_buy_method(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    method_id = int(callback.data.split(":")[2])
    data = await state.get_data()
    total = Decimal(data["quantity"]) * Decimal(data["unit_price"])
    # Audit fix (4 Dec 2026): the method picker promises "To pay:
    # total + fee" when a fee is set — the Send Money card must ask
    # for that same amount, not the fee-less total.
    fee = Decimal(data.get("fee", "0") or "0")
    async with session_factory() as session:
        method = await session.get(PaymentMethod, method_id)
    if method is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(method_id=method_id, method_name=method.name)
    await state.set_state(BuyStates.reference)
    text = (_step_prefix(lang, "reference", bool(data.get("is_accounts"))) + "\n\n"
            + t(
                "enter_payment_ref", lang,
                amount=money_str(total + fee),
                method=method.name,
                account=method.account_number,
            )
            + "\n\n" + t("buy_help_reference", lang))
    await answer_or_edit(
        callback, text, buy_step_keyboard(lang, "reference"),
    )


@router.callback_query(F.data.startswith("buy:qty:"))
async def cb_buy_quantity_stale(callback: CallbackQuery, lang: str):
    """Stale quantity tap (audit fix, 4 Dec 2026): the state-filtered
    handler above ignores taps from old messages, leaving a spinner
    that never ends. This fallback — registered after it, so live
    taps never reach here — answers with the expired-session notice."""
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.callback_query(F.data.startswith("buy:m:"))
async def cb_buy_method_stale(callback: CallbackQuery, lang: str):
    """Stale payment-method tap — same fallback as the quantity one."""
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.message(BuyStates.reference)
async def buy_reference(message: Message, lang: str, state: FSMContext, session_factory):
    from app.security import validate_reference  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    try:
        reference = validate_reference(message.text or "")
    except ValidationError:
        # Audit fix (4 Dec 2026): was a hard-coded EN/BN literal
        # duplicating free_pp_invalid_reference — one key, no drift.
        await message.answer(t("free_pp_invalid_reference", lang))
        return
    # Smart batch 4 #41 — warn at entry when the TrxID was already used
    # (typo or fraud attempt). The order still goes through — the admin
    # decides at approval, where the DUP flag also shows.
    async with session_factory() as session:
        if await payments_svc.reference_used(session, reference):
            await message.answer(t("duplicate_reference_warning", lang))
    await state.update_data(reference=reference)
    await state.set_state(BuyStates.screenshot)
    data = await state.get_data()
    text = (_step_prefix(lang, "screenshot", bool(data.get("is_accounts"))) + "\n\n"
            + t("enter_payment_screenshot", lang)
            + "\n\n" + t("buy_help_screenshot", lang))
    await message.answer(text, reply_markup=buy_step_keyboard(lang, "screenshot"))


@router.message(BuyStates.screenshot)
async def buy_screenshot(message: Message, lang: str, state: FSMContext):
    # The order is created ONLY after the screenshot arrives (owner order
    # 30 Nov 22:28). Anything that is not a photo gets a re-prompt.
    if proofs_svc.pick_photo(message) is None:
        await message.answer(t("invalid_screenshot", lang))
        return
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    try:
        tmp_path = await proofs_svc.download_proof(message.bot, message)
    except Exception:
        await message.answer(t("invalid_screenshot", lang))
        return
    await state.update_data(proof_tmp=str(tmp_path))
    total = Decimal(data["quantity"]) * Decimal(data["unit_price"])
    fee = Decimal(data.get("fee", "0") or "0")
    # Audit fix (4 Dec 2026): the help text promises "product,
    # quantity, total and TrxID" — the summary showed no product and
    # no payment method, so the buyer could not verify what they
    # were confirming. Names are stored in FSM state at the package
    # / method steps (no extra DB lookups here).
    summary = ""
    if data.get("product_name"):
        summary += f"📦 Product: {data['product_name']}\n"
    if data.get("method_name"):
        summary += f"💳 Method: {data['method_name']}\n"
    summary += t(
        "order_summary", lang,
        quantity=data["quantity"], total=money_str(total + fee), reference=data["reference"],
    )
    if fee > 0:
        summary += f"\n🧾 Fee: {money_str(fee)} BDT"
    if data.get("buyer_email"):
        summary += f"\n📧 Email: {data['buyer_email']}"
    if data.get("buyer_password"):
        # Masked — the buyer sees only that a password was given.
        summary += "\n🔑 Password: ••••••"
    text = (_step_prefix(lang, "confirm", bool(data.get("is_accounts"))) + "\n\n"
            + summary + "\n\n" + t("buy_help_confirm", lang))
    await message.answer(
        text,
        reply_markup=confirm_cancel_keyboard(lang, "buy:confirm", help_step="confirm"),
    )


@router.callback_query(F.data == "buy:confirm")
async def cb_buy_confirm(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    # Same stale-button guard as the sell confirm: FSM state is in-memory,
    # so a Confirm tapped after a restart must fail gracefully. The
    # screenshot is mandatory — no proof_tmp means the photo never came.
    if not all(k in data for k in ("product_id", "quantity", "method_id", "reference", "proof_tmp")):
        await state.clear()
        await answer_or_edit(callback, t("session_expired", lang), home_keyboard(lang))
        return
    # Audit fix (4 Dec 2026): clear the state BEFORE creating the
    # order — a double-tap Confirm otherwise races: both taps pass
    # the guard above before either create commits, and two orders
    # are created. `data` is already loaded, so nothing below needs
    # the live state; a failed create still discards the proof and
    # shows the error, exactly as before.
    await state.clear()
    product_name = "—"
    fee = Decimal(data.get("fee", "0") or "0")
    try:
        async with session_factory() as session:
            order = await orders_svc.create_buy_order(
                session, db_user,
                product_id=int(data["product_id"]),
                quantity=Decimal(data["quantity"]),
                payment_method_id=int(data["method_id"]),
                payment_reference=data["reference"],
                fee=fee,
                buyer_email=data.get("buyer_email"),
                buyer_password=data.get("buyer_password"),
            )
            product = await session.get(Product, int(data["product_id"]))
            if product is not None:
                product_name = product.name
    except (ValidationError, orders_svc.DuplicateOrderError) as exc:
        proofs_svc.discard_proof(data.get("proof_tmp"))
        await state.clear()
        await answer_or_edit(callback, f"❌ {exc}", home_keyboard(lang))
        return
    # The order exists now — move the screenshot to its final name and
    # record it. If the rename fails, keep the temp filename as the proof
    # so the screenshot is never silently lost.
    proof_name = Path(data["proof_tmp"]).name
    try:
        proof_name = proofs_svc.finalize_proof(data["proof_tmp"], "order", order.id)
    except Exception:
        pass
    async with session_factory() as session:
        db_order = await session.get(Order, order.id)
        if db_order is not None:
            db_order.payment_proof_path = proof_name
            await session.commit()
    await state.clear()
    await answer_or_edit(
        callback,
        t("order_created", lang, order_id=order.order_number, amount=money_str(order.total_amount)),
        order_created_keyboard(
            lang, order_number=order.order_number,
            amount=money_str(order.total_amount), amount_label="Total",
        ),
    )
    # The admin gets a DM for every new order — order ID, buyer, product,
    # quantity, total and status, with Approve/Reject right in the DM,
    # plus the payment screenshot photo.
    name = db_user.first_name or db_user.username or "-"
    email_line = f"📧 Buyer email: {data['buyer_email']}\n" if data.get("buyer_email") else ""
    password_line = ""
    if data.get("buyer_password"):
        # Admin-only DM: the admin needs the real password to log in.
        # display_password strips a user-typed "Password:" prefix.
        password_line = (
            f"🔑 Password: {free_acct_svc.display_password(data['buyer_password'])}\n"
        )
    admin_text = (
        "🛒 New buy order!\n"
        f"🆔 Order ID: {order.order_number}\n"
        f"👤 Buyer: {name} (@{db_user.username or '-'})\n"
        f"{email_line}"
        f"{password_line}"
        f"📦 Product: {product_name}\n"
        f"🔢 Quantity: {qty_str(data['quantity'])}\n"
        f"💰 Total: {money_str(order.total_amount)} BDT\n"
        "📌 Status: Pending\n"
        "📷 Payment screenshot attached."
    )
    await notify_admins_with_photo(
        callback.bot, proofs_svc.proof_dir() / proof_name, admin_text,
        session_factory=session_factory,
        reply_markup=admin_order_keyboard(
            order.id,
            dm_url=user_dm_url(db_user.username, db_user.telegram_id),
            dm_label="💬 DM Buyer",
        ),
    )
