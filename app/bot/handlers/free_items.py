"""PLAY POINT — Free Items menu (Avira link flow + free Play Points accounts).

Avira (owner order 30 Nov 19:12): link flow — the bot gives the user
Avira's official 92-day Prime trial link; the user completes the signup
on Avira's page (email -> activation mail -> Accept and install ->
password -> download). Full auto-submit from the bot is impossible:
Avira's form has reCAPTCHA and the VM egress proxy blocks headless
browsers (tested 30 Nov 19:05-19:15). The stock system (FreeVpnStock
table + free_vpn service) stays dormant in the background and can be
re-enabled if the owner stocks accounts later.

Free Play Points Account (owner order 1 Dec 14:05, USA-only 1 Dec 14:49):
the user picks one of the 6 Play Credit countries, gives a Google email
+ password. FREE is USA-only — any other country costs 50 BDT and the
bot offers the Buy flow for that country instead of a free request.
bot NEVER logs in anywhere — the owner takes the credentials from the
admin DM / dashboard, logs in on his own phone, enables Play Points,
then approves from the dashboard. One free account per user, enforced
in the service. The password message is deleted from the chat right
after it is saved, and the password is shown only to admins.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.handlers.common import answer_or_edit, notify_admins
from app.bot.keyboards import (
    admin_request_keyboard,
    back_home_keyboard,
    free_items_keyboard,
)
from app.i18n import t
from app.models import Product, User
from app.security import ValidationError
from app.services import free_accounts as free_acct_svc
from app.services import products as products_svc

AVIRA_TRIAL_URL = "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"

router = Router()


class FreeAccountStates(StatesGroup):
    email = State()
    password = State()
    confirm = State()
    waiting_code = State()  # user is sending the login code the admin asked for
    new_password = State()  # user is sending a NEW password after a wrong one


def _looks_like_email(text: str) -> bool:
    """Light check for the prompt step; the service re-validates strictly."""
    text = (text or "").strip()
    if "@" not in text or " " in text:
        return False
    local, _, domain = text.partition("@")
    return bool(local) and "." in domain


@router.callback_query(F.data == "menu:free_items")
async def cb_free_items_menu(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.clear()
    await answer_or_edit(
        callback,
        "🎁 " + t("choose_free_item", lang),
        free_items_keyboard(lang),
    )


@router.callback_query(F.data == "free:avira")
async def cb_free_avira(callback: CallbackQuery, lang: str):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("free_trial_link", lang), url=AVIRA_TRIAL_URL)],
        *back_home_keyboard(lang).inline_keyboard,
    ])
    await answer_or_edit(
        callback,
        t("free_item_avira_detail", lang),
        keyboard,
    )


@router.callback_query(F.data == "free:avira:claim")
async def cb_free_avira_claim_legacy(callback: CallbackQuery, lang: str):
    """Old 🛒 কিনুন buttons from messages sent before the link flow
    (30 Nov 18:58 card) now open the Avira link card instead of dying."""
    await cb_free_avira(callback, lang)


@router.callback_query(F.data == "free:playpoints")
async def cb_free_playpoints(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """Country picker for the free Play Points account (the 6 Play Credit
    countries). Blocked when the user already has an active request —
    one free account per user."""
    async with session_factory() as session:
        if await free_acct_svc.has_active_request(session, db_user.id):
            await answer_or_edit(callback, t("free_pp_already", lang), back_home_keyboard(lang))
            return
        countries = await products_svc.list_products(session, kind="play_credit")
    if not countries:
        await answer_or_edit(callback, t("not_found", lang), back_home_keyboard(lang))
        return
    rows = [[InlineKeyboardButton(
        text=f"{free_acct_svc.country_label(p)} — "
             f"{'🆓 FREE' if free_acct_svc.is_free_country(p) else '50 BDT'}",
        callback_data=f"free:pp:country:{p.id}",
    )] for p in countries]
    rows += back_home_keyboard(lang).inline_keyboard
    await state.clear()
    await answer_or_edit(
        callback, t("free_pp_choose_country", lang),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("free:pp:country:"))
async def cb_free_pp_country(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    product_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        product = await session.get(Product, product_id)
        buy_product = None
        if product is not None and not free_acct_svc.is_free_country(product):
            buy_product = await free_acct_svc.find_buy_account_product(session, product)
    if product is None or not product.is_active or product.kind != "play_credit":
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    if not free_acct_svc.is_free_country(product):
        # Owner order 1 Dec 2026: FREE is USA-only. Any other country
        # costs 50 BDT — offer the Buy flow for the same country
        # (buy:pkg:* is handled by the buy router, incl. the 50 BDT
        # price, quantity, payment + screenshot). No free request here.
        label = free_acct_svc.country_label(product)
        rows = []
        if buy_product is not None:
            rows.append([InlineKeyboardButton(
                text=t("free_pp_buy_button", lang),
                callback_data=f"buy:pkg:{buy_product.id}",
            )])
        else:
            rows.append([InlineKeyboardButton(
                text=t("free_pp_buy_button", lang), callback_data="menu:buy",
            )])
        rows += back_home_keyboard(lang).inline_keyboard
        await state.clear()
        await answer_or_edit(
            callback, t("free_pp_not_free", lang, country=label),
            InlineKeyboardMarkup(inline_keyboard=rows),
        )
        return
    await state.update_data(product_id=product.id, product_name=product.name)
    await state.set_state(FreeAccountStates.email)
    await answer_or_edit(callback, t("free_pp_ask_email", lang), back_home_keyboard(lang))


@router.message(FreeAccountStates.email)
async def msg_free_pp_email(message: Message, lang: str, state: FSMContext):
    email = (message.text or "").strip()
    if not _looks_like_email(email):
        await message.answer(t("free_pp_invalid_email", lang))
        return
    await state.update_data(email=email)
    await state.set_state(FreeAccountStates.password)
    await message.answer(t("free_pp_ask_password", lang))


@router.message(FreeAccountStates.password)
async def msg_free_pp_password(message: Message, lang: str, state: FSMContext):
    password = (message.text or "").strip()
    if not password:
        await message.answer(t("free_pp_ask_password", lang))
        return
    # Safety: remove the password from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await state.update_data(password=password)
    await state.set_state(FreeAccountStates.confirm)
    data = await state.get_data()
    text = (
        f"{t('free_pp_confirm_title', lang)}\n\n"
        f"🌍 Country: {data.get('product_name', '—')}\n"
        f"📧 Email: {data.get('email', '—')}\n"
        f"🔑 Password: ••••••\n\n"
        f"{t('free_pp_confirm_note', lang)}"
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Confirm", callback_data="free:pp:confirm"),
         InlineKeyboardButton(text="❌ Cancel", callback_data="free:pp:cancel")],
        *back_home_keyboard(lang).inline_keyboard,
    ])
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == "free:pp:confirm")
async def cb_free_pp_confirm(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    try:
        async with session_factory() as session:
            req = await free_acct_svc.create_request(
                session, db_user, int(data["product_id"]),
                data["email"], data["password"],
            )
    except (ValidationError, KeyError, ValueError) as exc:
        await state.clear()
        await answer_or_edit(callback, f"❌ {exc}", back_home_keyboard(lang))
        return
    await state.clear()
    await answer_or_edit(callback, t("free_pp_created", lang), back_home_keyboard(lang))
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        f"🎮 New free Play Points account request FA-{req.id}\n"
        f"👤 {name} (@{db_user.username or '-'})\n"
        f"🆔 {db_user.telegram_id}\n"
        f"🌍 Country: {data.get('product_name', '—')}\n"
        f"📧 Email: {req.email}\n"
        f"🔑 Password: {req.password}"
    )
    await notify_admins(
        callback.bot, admin_text, session_factory=session_factory,
        reply_markup=admin_request_keyboard("fa", req.id),
    )


@router.callback_query(F.data == "free:pp:cancel")
async def cb_free_pp_cancel(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.clear()
    await answer_or_edit(
        callback, t("free_pp_cancelled", lang), free_items_keyboard(lang),
    )


@router.callback_query(F.data.startswith("free:pp:send_code:"))
async def cb_free_pp_send_code(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """User taps 'Send code' after the admin asked for a login code —
    the next text they send is saved as the code for this request."""
    req_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        req = await free_acct_svc.get_request(session, req_id)
    if req is None or req.user_id != db_user.id or req.status != "pending" or req.code_requested_at is None:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(code_req_id=req.id)
    await state.set_state(FreeAccountStates.waiting_code)
    await answer_or_edit(callback, t("free_code_ask_code", lang), back_home_keyboard(lang))


@router.message(
    StateFilter(None, FreeAccountStates.waiting_code),
    F.text.regexp(r"^\d{6}$"),
)
async def msg_free_pp_code_auto(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    """Smart batch 3 #28: a 6-digit message from a user with a pending
    code request IS the code — no button tap needed. The user just
    types the code and the bot catches it. Only matches when the user
    is idle or already waiting for a code, so a 6-digit quantity in a
    buy/sell flow is never swallowed."""
    code = (message.text or "").strip()
    async with session_factory() as session:
        req = await free_acct_svc.get_pending_code_request(session, db_user.id)
    if req is None:
        return
    await _submit_code(message, req.id, code, lang, state, session_factory)


async def _submit_code(message: Message, req_id: int, code: str, lang: str,
                       state: FSMContext, session_factory) -> None:
    """Save a typed login code, delete it from the chat (like the
    password) and forward it to the admins."""
    try:
        async with session_factory() as session:
            req = await free_acct_svc.submit_code(session, req_id, code)
            from app.models import User as _User
            user = await session.get(_User, req.user_id)
    except (ValidationError, ValueError) as exc:
        await state.clear()
        await message.answer(f"❌ {exc}")
        return
    await state.clear()
    # Safety: remove the code from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(t("free_code_sent", lang))
    type_label = t(f"free_code_type_{req.code_type or 'otp'}", "en")
    await notify_admins(
        message.bot,
        t("free_code_received_admin", "en", req_id=req.id,
          username=(user.username or "-") if user else "-",
          telegram_id=user.telegram_id if user else "-",
          type_label=type_label, code=code),
        reply_markup=admin_request_keyboard("fa", req.id),
        session_factory=session_factory,
    )


@router.message(FreeAccountStates.waiting_code)
async def msg_free_pp_code(message: Message, lang: str, session_factory, state: FSMContext):
    """Save the login code the user typed, delete it from the chat
    (like the password), and forward it to the admins."""
    code = (message.text or "").strip()
    data = await state.get_data()
    req_id = data.get("code_req_id")
    if not code or not req_id:
        await message.answer(t("free_code_ask_code", lang))
        return
    await _submit_code(message, int(req_id), code, lang, state, session_factory)


@router.callback_query(F.data.startswith("free:pp:new_password:"))
async def cb_free_pp_new_password(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    """User taps 'Send new password' after the admin marked the old one
    incorrect — the next text they send replaces the saved password."""
    req_id = int(callback.data.split(":")[3])
    async with session_factory() as session:
        req = await free_acct_svc.get_request(session, req_id)
    if req is None or req.user_id != db_user.id or req.status != "pending":
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await state.update_data(new_password_req_id=req.id)
    await state.set_state(FreeAccountStates.new_password)
    await answer_or_edit(callback, t("free_new_password_ask", lang), back_home_keyboard(lang))


@router.message(FreeAccountStates.new_password)
async def msg_free_pp_new_password(message: Message, lang: str, session_factory, state: FSMContext):
    """Save the NEW password (after the user reset it), delete it from
    the chat (like the first password), and tell the admins to retry."""
    password = (message.text or "").strip()
    data = await state.get_data()
    req_id = data.get("new_password_req_id")
    if not password or not req_id:
        await message.answer(t("free_new_password_ask", lang))
        return
    try:
        async with session_factory() as session:
            req = await free_acct_svc.update_password(session, int(req_id), password)
            user = await session.get(User, req.user_id)
    except (ValidationError, ValueError) as exc:
        await state.clear()
        await message.answer(f"❌ {exc}")
        return
    await state.clear()
    # Safety: remove the password from the chat history right away.
    try:
        await message.delete()
    except Exception:
        pass
    await message.answer(t("free_new_password_saved", lang))
    await notify_admins(
        message.bot,
        t("free_password_received_admin", "en", req_id=req.id,
          username=(user.username or "-") if user else "-",
          telegram_id=user.telegram_id if user else "-",
          password=password),
        reply_markup=admin_request_keyboard("fa", req.id),
        session_factory=session_factory,
    )
