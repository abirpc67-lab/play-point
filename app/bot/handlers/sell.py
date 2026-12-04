"""PLAY POINT — Sell + Quick Sell flows.

Play Credit -> country -> quantity -> estimated payout -> confirm.
Payout waits in the wallet's pending balance until an admin approves.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from app.bot.handlers.common import (
    answer_or_edit,
    notify_admins,
    notify_admins_with_photo,
    user_dm_url,
)
from app.bot.keyboards import (
    admin_order_keyboard,
    back_home_keyboard,
    confirm_cancel_keyboard,
    home_keyboard,
    order_created_keyboard,
    sell_category_keyboard,
    sell_country_keyboard,
)
from app.i18n import t
from app.models import Order, Product, SupportTicket
from app.security import ValidationError, validate_gpa_order_id
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import proofs as proofs_svc
from app.utils import is_valid_quantity, money_str, qty_str

router = Router()


class SellStates(StatesGroup):
    quantity = State()
    custom_amount = State()
    # Coupon cashback (owner order 2 Dec 2026): after confirming a coupon
    # sell, the user must send the Google Play Order ID (GPA...) and a
    # Budget & history screenshot before the order is created.
    gpa_id = State()
    screenshot = State()


def _kind_from_prefix(data: str) -> str:
    return "quick_sell" if data.startswith("qsell:") else "sell"


async def _priced_products(session, products: list, kind: str):
    """Split a sell listing into (products to show, {id: sell_rate}).

    Audit fix (4 Dec 2026): countries with an UNSET sell rate
    (Japan/Hong Kong/Saudi Arabia Play Credit) were tappable dead
    ends — the tap only ever showed generic `not_configured`. For
    Play Credit they are dropped from the list entirely. Other
    kinds keep every product (the Custom Amount product has no rate
    by design — it routes to a ticket, not an order), and the rate
    is shown on the button only where one exists."""
    prices: dict[int, Decimal] = {}
    kept = []
    for p in products:
        price = await products_svc.get_active_price(session, p.id)
        if price is not None and price.sell_rate is not None:
            prices[p.id] = price.sell_rate
        if kind == "play_credit" and p.id not in prices:
            # Unset sell rate (Japan / Hong Kong / Saudi Arabia):
            # a tappable dead end — drop it from the list instead of
            # showing generic `not_configured` after the tap.
            continue
        kept.append(p)
    return kept, prices


@router.callback_query(F.data == "menu:sell")
async def cb_sell_menu(callback: CallbackQuery, lang: str, state: FSMContext):
    # Dropping out of a sell flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    await state.update_data(kind="sell")
    await answer_or_edit(
        callback,
        "💸 " + ("Choose what to sell:" if lang == "en" else "কী বিক্রি করবেন বেছে নিন:"),
        sell_category_keyboard(lang),
    )


@router.callback_query(F.data == "menu:coupon_sell")
async def cb_coupon_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    # Dropping out of a sell flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "coupon", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
        products, prices = await _priced_products(session, products, "coupon")
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "🏷️ " + t("choose_coupon", lang),
        sell_country_keyboard(lang, products, "sell", prices=prices),
    )


@router.callback_query(F.data == "menu:playpass_sell")
async def cb_playpass_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    # Dropping out of a sell flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "playpass_offer", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
        products, prices = await _priced_products(session, products, "playpass_offer")
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "🎮 " + t("choose_playpass", lang),
        sell_country_keyboard(lang, products, "sell", prices=prices),
    )


@router.callback_query(F.data == "menu:star_sell")
async def cb_star_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    # Star Sell — owner order 30 Nov 19:46: 150/250/350/500/750/1000
    # stars at 1.1 BDT per star (totals 165/275/385/550/825/1100 BDT).
    # Dropping out of a sell flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "star", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
        products, prices = await _priced_products(session, products, "star")
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⭐ " + t("choose_star", lang),
        sell_country_keyboard(lang, products, "sell", prices=prices),
    )


@router.callback_query(F.data == "menu:quick_sell")
async def cb_quick_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    # Quick Sell was removed by owner order 30 Nov 15:18 — the button still
    # exists on OLD dashboard messages Telegram never updates, so it now
    # opens PlayPass Offer Sell instead of the removed flow.
    await cb_playpass_sell_menu(callback, lang, session_factory, state)


@router.callback_query(F.data.startswith(("sell:cat:", "qsell:cat:")))
async def cb_sell_category(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    category = callback.data.split(":")[2]
    kind = _kind_from_prefix(callback.data)
    await state.update_data(kind=kind, category=category)
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == category, Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
        products, prices = await _priced_products(session, products, category)
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    if category == "point_sell":
        title = t("choose_package", lang)
    elif category == "star":
        title = "⭐ " + t("choose_star", lang)
    else:
        title = "🎮 " + ("Choose the country:" if lang == "en" else "দেশ বেছে নিন:")
    await answer_or_edit(
        callback,
        title,
        sell_country_keyboard(
            lang, products, kind, prices=prices,
            per_unit=(category == "play_credit"),
        ),
    )


@router.callback_query(F.data.startswith(("sell:prod:", "qsell:prod:")))
async def cb_sell_product(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    product_id = int(callback.data.split(":")[2])
    kind = _kind_from_prefix(callback.data)
    await state.update_data(kind=kind)
    async with session_factory() as session:
        product = await session.get(Product, product_id)
        price = None
        if product is not None:
            price = await products_svc.get_active_price(session, product.id)
    if (
        product is not None and product.kind in ("point_sell", "star")
        and price is not None and price.min_qty < price.max_qty
    ):
        # ✏️ Custom Amount — no rate needed: ask for the amount, then
        # connect the user to the admin (owner order 30 Nov 15:55 points,
        # 30 Nov 19:51 stars).
        await state.update_data(
            product_id=str(product.id),
            product_name=product.name,
            product_kind=product.kind,
            min_qty=str(price.min_qty),
            max_qty=str(price.max_qty),
        )
        await state.set_state(SellStates.custom_amount)
        prompt_key = (
            "enter_custom_amount_star" if product.kind == "star"
            else "enter_custom_amount"
        )
        await answer_or_edit(
            callback,
            t(prompt_key, lang, min_q=qty_str(price.min_qty), max_q=qty_str(price.max_qty)),
            back_home_keyboard(lang),
        )
        return
    if product is None or price is None or price.sell_rate is None:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    # Category = the product kind, so the confirm step works even when the
    # user reached this product without going through sell:cat: (coupons).
    await state.update_data(category=product.kind)
    await state.update_data(
        product_id=str(product.id),
        product_name=product.name,
        rate=str(price.sell_rate),
        min_qty=str(price.min_qty),
        max_qty=str(price.max_qty),
    )
    if product.kind in ("point_sell", "star", "coupon", "playpass_offer") and price.min_qty == price.max_qty:
        # Fixed packages (200/400/... Points; 150/250/... Stars; $1/$2/...
        # Coupons; Roblox 80% $5 Offer) — the package size IS the quantity,
        # so skip the quantity prompt and go to confirm directly. The
        # Custom Amount product has min < max, so it falls through to the
        # quantity prompt below.
        # NOTE: for point_sell, star, coupon and playpass_offer, sell_rate
        # is the TOTAL package price (owner's price list, e.g. 600 Points
        # = 850 BDT, 150 Stars = 165 BDT, $1 Coupon = 45 BDT, Roblox 80%
        # $5 Offer = 60 BDT), NOT a per-unit rate — per-unit rates would
        # round wrong (850/600 = 1.4166...).
        quantity = price.min_qty
        payout = price.sell_rate
        fee = Decimal("0")
        async with session_factory() as session:
            fee = await admin_svc.get_fee(session)
        payout_shown = max(Decimal("0"), payout - fee)
        await state.update_data(quantity=str(quantity), payout=str(payout), fee=str(fee))
        emoji = {"star": "⭐", "coupon": "🏷️", "playpass_offer": "🎮"}.get(
            product.kind, "🪙",
        )
        package_text = (
            f"{emoji} {product.name}\n"
            + t("sell_estimated_package", lang, payout=money_str(payout_shown))
        )
        if fee > 0:
            package_text += f"\n🧾 Fee: {money_str(fee)} BDT"
        await answer_or_edit(
            callback,
            package_text,
            confirm_cancel_keyboard(lang, "sell:confirm"),
        )
        return
    await state.set_state(SellStates.quantity)
    await answer_or_edit(
        callback,
        f"{product.name}\n"
        # Audit fix (4 Dec 2026): the per-unit rate was hidden until
        # AFTER the user typed a quantity — show it up front.
        f"💰 Rate: {money_str(price.sell_rate)} BDT per unit\n"
        + t("enter_quantity", lang, min_q=qty_str(price.min_qty), max_q=qty_str(price.max_qty)),
        back_home_keyboard(lang),
    )


@router.message(SellStates.quantity)
async def sell_quantity(message: Message, lang: str, state: FSMContext, session_factory):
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
    payout = quantity * Decimal(data["rate"])
    fee = Decimal("0")
    async with session_factory() as session:
        fee = await admin_svc.get_fee(session)
    payout_shown = max(Decimal("0"), payout - fee)
    await state.update_data(quantity=str(quantity), payout=str(payout), fee=str(fee))
    # Audit fix (4 Dec 2026): the estimate showed payout + rate but
    # not WHICH product or quantity — the user could not verify what
    # they were about to confirm.
    estimated = (
        f"📦 {data.get('product_name', '—')}\n"
        f"🔢 Quantity: {qty_str(quantity)}\n"
        + t("sell_estimated", lang, payout=money_str(payout_shown), rate=money_str(Decimal(data["rate"])))
    )
    if fee > 0:
        estimated += f"\n🧾 Fee: {money_str(fee)} BDT"
    await message.answer(
        estimated,
        reply_markup=confirm_cancel_keyboard(lang, "sell:confirm"),
    )


@router.message(SellStates.custom_amount)
async def sell_custom_amount(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    """Custom Amount — user types any amount (e.g. 985), then the request
    goes straight to the admin: saved as a ticket + the admin is notified,
    and the user gets a Contact Admin button."""
    data = await state.get_data()
    # Audit fix (4 Dec 2026): the invalid-input reply always showed
    # the POINTS prompt, even for stars — pick the prompt by kind,
    # and state the valid range instead of making the user guess.
    is_star = data.get("product_kind", "point_sell") == "star"
    quantity = is_valid_quantity(message.text or "")
    if (
        quantity is None
        or quantity < Decimal(data["min_qty"])
        or quantity > Decimal(data["max_qty"])
    ):
        await message.answer(t(
            "enter_custom_amount_star" if is_star else "enter_custom_amount",
            lang, min_q=qty_str(data["min_qty"]), max_q=qty_str(data["max_qty"]),
        ))
        return
    unit = "stars" if is_star else "points"
    item_name = "Telegram Stars" if is_star else "Play Points"
    async with session_factory() as session:
        session.add(SupportTicket(
            user_id=db_user.id,
            subject=f"Custom sell request: {quantity} {unit}",
            message=(
                f"User @{db_user.username or db_user.telegram_id} "
                f"wants to sell {quantity} {item_name} (custom amount)."
            ),
        ))
        await session.commit()
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        ("⭐" if is_star else "🪙") + " New custom sell request\n"
        f"👤 {name} (@{db_user.username or '-'})\n"
        f"🆔 {db_user.telegram_id}\n"
        f"🔢 Amount: {quantity} {unit}"
    )
    await notify_admins(message.bot, admin_text, session_factory=session_factory)
    await state.clear()
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("contact_admin", lang), url="https://t.me/abirhasan6738",
        )],
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")],
    ])
    await message.answer(
        t(
            "custom_request_sent_star" if is_star else "custom_request_sent",
            lang, amount=quantity,
        ),
        reply_markup=keyboard,
    )


@router.callback_query(F.data == "sell:confirm")
async def cb_sell_confirm(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    # Buttons on old messages outlive the in-memory FSM state: after a bot
    # restart the state is empty, so a stale Confirm must fail gracefully
    # instead of crashing with KeyError and leaving the user hanging.
    if not all(k in data for k in ("category", "quantity", "product_id")):
        await state.clear()
        await answer_or_edit(callback, t("session_expired", lang), home_keyboard(lang))
        return
    # Audit fix (4 Dec 2026): this handler has no StateFilter, so a
    # Confirm tapped on an OLD message while the user is already in
    # the coupon proof flow (gpa_id / screenshot) re-ran the coupon
    # branch and sent a duplicate GPA ask. Ignore it — the flow is
    # already in progress on the current message.
    current_state = await state.get_state()
    if current_state in (SellStates.gpa_id.state, SellStates.screenshot.state):
        await callback.answer()
        return
    kind = data.get("kind", "sell")
    product_name = data.get("category", "—")
    fee = Decimal(data.get("fee", "0") or "0")
    if data.get("category") == "coupon":
        # Coupon cashback (owner order 2 Dec 2026): the order is created
        # ONLY after the GPA Order ID + Budget & history screenshot arrive.
        await state.set_state(SellStates.gpa_id)
        await answer_or_edit(callback, t("coupon_gpa_ask", lang), back_home_keyboard(lang))
        return
    # Audit fix (4 Dec 2026): clear the state BEFORE creating the
    # order — a double-tap Confirm otherwise races past the guard
    # above and creates two orders. `data` is already loaded, so
    # nothing below needs the live state.
    await state.clear()
    try:
        async with session_factory() as session:
            if kind == "quick_sell":
                order = await orders_svc.create_quick_sell(
                    session, db_user, data["category"], Decimal(data["quantity"]),
                    product_id=int(data["product_id"]), fee=fee,
                )
            else:
                order = await orders_svc.create_sell_order(
                    session, db_user, data["category"], Decimal(data["quantity"]),
                    product_id=int(data["product_id"]), fee=fee,
                )
            product = await session.get(Product, int(data["product_id"]))
            if product is not None:
                product_name = product.name
    except (ValidationError, orders_svc.DuplicateOrderError) as exc:
        await state.clear()
        await answer_or_edit(callback, f"❌ {exc}", home_keyboard(lang))
        return
    await state.clear()
    await answer_or_edit(
        callback,
        t("sell_order_created", lang, order_id=order.order_number, amount=money_str(order.payout_amount or 0)),
        order_created_keyboard(
            lang, order_number=order.order_number,
            amount=money_str(order.payout_amount or 0), amount_label="Payout",
        ),
    )
    # The admin gets a DM for every new order — order ID, seller, product,
    # quantity, payout and status, with Approve/Reject right in the DM.
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        "🛒 New sell order!\n"
        f"🆔 Order ID: {order.order_number}\n"
        f"👤 Seller: {name} (@{db_user.username or '-'})\n"
        f"📦 Product: {product_name}\n"
        f"🔢 Quantity: {qty_str(data['quantity'])}\n"
        f"💰 Payout: {money_str(order.payout_amount or 0)} BDT\n"
        "📌 Status: Pending"
    )
    await notify_admins(
        callback.bot, admin_text, session_factory=session_factory,
        reply_markup=admin_order_keyboard(
            order.id,
            dm_url=user_dm_url(db_user.username, db_user.telegram_id),
            dm_label="💬 DM Seller",
        ),
    )


# ---------------------------------------------------------------- coupon cashback

@router.message(SellStates.gpa_id)
async def msg_sell_gpa_id(message: Message, lang: str, state: FSMContext, session_factory):
    """Step 1 of coupon proof: the Google Play Order ID (GPA...).

    Format-checked first, then rejected when the ID was already used —
    each order can only be claimed once."""
    try:
        gpa_id = validate_gpa_order_id(message.text or "")
    except ValidationError:
        await message.answer(t("coupon_gpa_invalid", lang))
        return
    async with session_factory() as session:
        if await payments_svc.reference_used(session, gpa_id):
            await message.answer(t("coupon_gpa_duplicate", lang))
            return
    await state.update_data(gpa_id=gpa_id)
    await state.set_state(SellStates.screenshot)
    # Audit fix (4 Dec 2026): this ask had no keyboard — no Back,
    # no Home, no exit at all. A wrong step here left the user stuck
    # (only /start got them out).
    await message.answer(t("coupon_screenshot_ask", lang), reply_markup=back_home_keyboard(lang))


@router.message(SellStates.screenshot)
async def msg_sell_screenshot(message: Message, lang: str, state: FSMContext, session_factory):
    """Step 2 of coupon proof: the Budget & history screenshot.

    The order is created ONLY after the photo arrives (same gating as
    the buy/deposit screenshot flow). Anything that is not a photo
    gets a re-prompt."""
    if proofs_svc.pick_photo(message) is None:
        # Audit fix (4 Dec 2026): the re-prompt had no keyboard either.
        await message.answer(t("invalid_screenshot", lang), reply_markup=back_home_keyboard(lang))
        return
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    try:
        tmp_path = await proofs_svc.download_proof(message.bot, message)
    except Exception:
        await message.answer(t("invalid_screenshot", lang), reply_markup=back_home_keyboard(lang))
        return
    await state.update_data(proof_tmp=str(tmp_path))
    product_name = data.get("category", "—")
    async with session_factory() as session:
        product = await session.get(Product, int(data["product_id"]))
        if product is not None:
            product_name = product.name
    await message.answer(
        t(
            "coupon_order_summary", lang,
            product=product_name,
            gpa=data.get("gpa_id", "—"),
            payout=money_str(Decimal(data.get("payout", "0") or "0")),
        ),
        reply_markup=confirm_cancel_keyboard(lang, "sell:confirm_proof"),
    )


@router.callback_query(F.data == "sell:confirm_proof")
async def cb_sell_confirm_proof(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """Create the coupon sell order — only reachable after the GPA Order
    ID + screenshot were both supplied (same stale-button guard as the
    other confirm handlers)."""
    data = await state.get_data()
    if not all(k in data for k in ("category", "quantity", "product_id", "gpa_id", "proof_tmp")):
        await state.clear()
        await answer_or_edit(callback, t("session_expired", lang), home_keyboard(lang))
        return
    # Audit fix (4 Dec 2026): clear the state BEFORE creating the
    # order — same double-tap race as the other confirm handlers.
    await state.clear()
    kind = data.get("kind", "sell")
    product_name = data.get("category", "—")
    fee = Decimal(data.get("fee", "0") or "0")
    try:
        async with session_factory() as session:
            if kind == "quick_sell":
                order = await orders_svc.create_quick_sell(
                    session, db_user, data["category"], Decimal(data["quantity"]),
                    product_id=int(data["product_id"]), fee=fee,
                    payment_reference=data["gpa_id"],
                )
            else:
                order = await orders_svc.create_sell_order(
                    session, db_user, data["category"], Decimal(data["quantity"]),
                    product_id=int(data["product_id"]), fee=fee,
                    payment_reference=data["gpa_id"],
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
        t("sell_order_created", lang, order_id=order.order_number, amount=money_str(order.payout_amount or 0)),
        order_created_keyboard(
            lang, order_number=order.order_number,
            amount=money_str(order.payout_amount or 0), amount_label="Payout",
        ),
    )
    # The admin gets a DM for every new coupon order — Order ID, GPA ID,
    # seller, product, payout and status, WITH the Budget & history
    # screenshot photo attached, and Approve/Reject right in the DM.
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        "🛒 New coupon sell order!\n"
        f"🆔 Order ID: {order.order_number}\n"
        f"👤 Seller: {name} (@{db_user.username or '-'})\n"
        f"📦 Product: {product_name}\n"
        f"🔢 GPA Order ID: {data['gpa_id']}\n"
        f"💰 Payout: {money_str(order.payout_amount or 0)} BDT\n"
        "📌 Status: Pending\n"
        "📷 Budget & history screenshot attached."
    )
    await notify_admins_with_photo(
        callback.bot, proofs_svc.proof_dir() / proof_name, admin_text,
        session_factory=session_factory,
        reply_markup=admin_order_keyboard(
            order.id,
            dm_url=user_dm_url(db_user.username, db_user.telegram_id),
            dm_label="💬 DM Seller",
        ),
    )
