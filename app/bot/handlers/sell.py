"""PLAY POINT — Sell + Quick Sell flows.

Play Credit -> country -> quantity -> estimated payout -> confirm.
Payout waits in the wallet's pending balance until an admin approves.
"""
from __future__ import annotations

from decimal import Decimal

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from app.bot.handlers.common import answer_or_edit, notify_admins, user_dm_url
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
from app.models import Product, SupportTicket
from app.security import ValidationError
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import products as products_svc
from app.utils import is_valid_quantity, money_str, qty_str

router = Router()


class SellStates(StatesGroup):
    quantity = State()
    custom_amount = State()


def _kind_from_prefix(data: str) -> str:
    return "quick_sell" if data.startswith("qsell:") else "sell"


@router.callback_query(F.data == "menu:sell")
async def cb_sell_menu(callback: CallbackQuery, lang: str, state: FSMContext):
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
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "coupon", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "🏷️ " + t("choose_coupon", lang),
        sell_country_keyboard(lang, products, "sell"),
    )


@router.callback_query(F.data == "menu:playpass_sell")
async def cb_playpass_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "playpass_offer", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "🎮 " + t("choose_playpass", lang),
        sell_country_keyboard(lang, products, "sell"),
    )


@router.callback_query(F.data == "menu:star_sell")
async def cb_star_sell_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    # Star Sell — owner order 30 Nov 19:46: 150/250/350/500/750/1000
    # stars at 1.1 BDT per star (totals 165/275/385/550/825/1100 BDT).
    await state.clear()
    await state.update_data(kind="sell")
    async with session_factory() as session:
        result = await session.execute(
            select(Product)
            .where(Product.kind == "star", Product.is_active.is_(True))
            .order_by(Product.id)
        )
        products = list(result.scalars().all())
    if not products:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⭐ " + t("choose_star", lang),
        sell_country_keyboard(lang, products, "sell"),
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
        sell_country_keyboard(lang, products, kind),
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
            product_kind=product.kind,
            min_qty=str(price.min_qty),
            max_qty=str(price.max_qty),
        )
        await state.set_state(SellStates.custom_amount)
        prompt_key = (
            "enter_custom_amount_star" if product.kind == "star"
            else "enter_custom_amount"
        )
        await answer_or_edit(callback, t(prompt_key, lang), back_home_keyboard(lang))
        return
    if product is None or price is None or price.sell_rate is None:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    # Category = the product kind, so the confirm step works even when the
    # user reached this product without going through sell:cat: (coupons).
    await state.update_data(category=product.kind)
    await state.update_data(
        product_id=str(product.id),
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
    estimated = t("sell_estimated", lang, payout=money_str(payout_shown), rate=money_str(Decimal(data["rate"])))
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
    quantity = is_valid_quantity(message.text or "")
    if (
        quantity is None
        or quantity < Decimal(data["min_qty"])
        or quantity > Decimal(data["max_qty"])
    ):
        await message.answer(t("enter_custom_amount", lang))
        return
    is_star = data.get("product_kind", "point_sell") == "star"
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
    kind = data.get("kind", "sell")
    product_name = data.get("category", "—")
    fee = Decimal(data.get("fee", "0") or "0")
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
