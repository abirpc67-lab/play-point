"""PLAY POINT — Buy Play Points flow.

package -> quantity -> payment method -> reference -> confirm -> order.
Prices come from the admin-configured product prices; nothing is hard-coded.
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
    confirm_cancel_keyboard,
    home_keyboard,
    order_created_keyboard,
    package_keyboard,
    payment_method_keyboard,
)
from app.i18n import t
from app.models import Category, Order, PaymentMethod, Product
from app.security import ValidationError
from app.services import admin as admin_svc
from app.services import orders as orders_svc
from app.services import payments as payments_svc
from app.services import products as products_svc
from app.services import proofs as proofs_svc
from app.utils import is_valid_quantity, money_str, qty_str

router = Router()


class BuyStates(StatesGroup):
    quantity = State()
    method = State()
    reference = State()
    screenshot = State()


def _is_accounts_category(category: Category | None) -> bool:
    # Play Points Accounts (owner order 30 Nov 20:12): buyers must use
    # their own email — shown on the country list and the package screen.
    return category is not None and category.name == "👤 Play Points Accounts"


@router.callback_query(F.data == "menu:buy")
async def cb_buy_menu(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    # Dropping out of a buy flow abandons any unconfirmed screenshot.
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    async with session_factory() as session:
        categories = await products_svc.list_categories(session, kind="buy")
    if not categories:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback, t("choose_buy_category", lang), buy_category_keyboard(lang, categories)
    )


@router.callback_query(F.data.startswith("buy:cat:"))
async def cb_buy_category(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    category_id = int(callback.data.split(":")[2])
    async with session_factory() as session:
        category = await session.get(Category, category_id)
        products = await products_svc.list_products(session, kind="buy")
        priced = []
        for p in products:
            if p.category_id != category_id:
                continue
            price = await products_svc.get_active_price(session, p.id)
            if price is not None and price.buy_price is not None:
                priced.append(p)
    if not priced:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    title = t("choose_package", lang)
    if _is_accounts_category(category):
        title += "\n" + t("buy_accounts_email_note", lang)
    await answer_or_edit(
        callback, title, package_keyboard(lang, priced)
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
    await state.update_data(
        product_id=product_id,
        unit_price=str(price.buy_price),
        min_qty=str(price.min_qty),
        max_qty=str(price.max_qty),
    )
    await state.set_state(BuyStates.quantity)
    text = f"📦 {product.name}\n"
    if _is_accounts_category(category):
        text += t("buy_accounts_email_note", lang) + "\n"
    text += t("enter_quantity", lang, min_q=qty_str(price.min_qty), max_q=qty_str(price.max_qty))
    await answer_or_edit(callback, text, back_home_keyboard(lang))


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
    await state.set_state(BuyStates.method)
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
        fee = await admin_svc.get_fee(session)
        last = await wallet_last_method(session, db_user.id)
    if not methods:
        await state.clear()
        await message.answer(t("not_configured", lang), reply_markup=home_keyboard(lang))
        return
    total = quantity * Decimal(data["unit_price"])
    await state.update_data(fee=str(fee))
    total_text = f"💰 Total: {money_str(total)} BDT"
    if fee > 0:
        total_text += f"\n🧾 Fee: {money_str(fee)} BDT\n💰 To pay: {money_str(total + fee)} BDT"
    await message.answer(
        total_text + "\n\n"
        + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:"),
        reply_markup=payment_method_keyboard(lang, methods, "buy", last),
    )


@router.callback_query(F.data.startswith("buy:m:"), StateFilter(BuyStates.method))
async def cb_buy_method(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    method_id = int(callback.data.split(":")[2])
    data = await state.get_data()
    total = Decimal(data["quantity"]) * Decimal(data["unit_price"])
    async with session_factory() as session:
        method = await session.get(PaymentMethod, method_id)
    if method is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(method_id=method_id)
    await state.set_state(BuyStates.reference)
    await answer_or_edit(
        callback,
        t(
            "enter_payment_ref", lang,
            amount=money_str(total),
            method=method.name,
            account=method.account_number,
        ),
        back_home_keyboard(lang),
    )


@router.message(BuyStates.reference)
async def buy_reference(message: Message, lang: str, state: FSMContext, session_factory):
    from app.security import validate_reference  # noqa: PLC0415
    from app.services import payments as payments_svc  # noqa: PLC0415
    try:
        reference = validate_reference(message.text or "")
    except ValidationError:
        await message.answer(
            "❌ " + ("Invalid reference. Send the 8-10 character transaction ID "
                     "from bKash/Nagad (letters + digits)."
                     if lang == "en" else "ভুল রেফারেন্স। bKash/Nagad-এর ৮–১০ অক্ষরের "
                     "ট্রানজাকশন আইডি পাঠান (অক্ষর + সংখ্যা)।")
        )
        return
    # Smart batch 4 #41 — warn at entry when the TrxID was already used
    # (typo or fraud attempt). The order still goes through — the admin
    # decides at approval, where the DUP flag also shows.
    async with session_factory() as session:
        if await payments_svc.reference_used(session, reference):
            await message.answer(t("duplicate_reference_warning", lang))
    await state.update_data(reference=reference)
    await state.set_state(BuyStates.screenshot)
    await message.answer(t("enter_payment_screenshot", lang))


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
    summary = t(
        "order_summary", lang,
        quantity=data["quantity"], total=money_str(total + fee), reference=data["reference"],
    )
    if fee > 0:
        summary += f"\n🧾 Fee: {money_str(fee)} BDT"
    await message.answer(
        summary,
        reply_markup=confirm_cancel_keyboard(lang, "buy:confirm"),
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
    admin_text = (
        "🛒 New buy order!\n"
        f"🆔 Order ID: {order.order_number}\n"
        f"👤 Buyer: {name} (@{db_user.username or '-'})\n"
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
