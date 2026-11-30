"""PLAY POINT — Free Items menu (stock system).

Owner order 30 Nov 18:54: stock system — the bot auto-delivers Avira
accounts from admin-stocked inventory, mirroring @goriberbondhu_shop_bot's
free Avira Phantom VPN (3 Months) offer. Proton VPN was removed by owner
order 30 Nov 18:54 ("Proton-টা আপাতত থাকবে বাদ").

Flow: Free Items -> Avira card (price Free, 3 Month, live stock count)
-> 🛒 কিনুন -> one account per user from stock, or the exact out-of-stock
message the other bot shows when empty.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import back_home_keyboard, free_items_keyboard
from app.i18n import t
from app.services import free_vpn as free_vpn_svc

router = Router()


@router.callback_query(F.data == "menu:free_items")
async def cb_free_items_menu(
    callback: CallbackQuery, lang: str, session_factory, state: FSMContext,
):
    await state.clear()
    async with session_factory() as session:
        stock = await free_vpn_svc.available_count(session)
    await answer_or_edit(
        callback,
        "🎁 " + t("choose_free_item", lang),
        free_items_keyboard(lang, stock),
    )


@router.callback_query(F.data == "free:avira")
async def cb_free_avira(callback: CallbackQuery, lang: str, session_factory):
    async with session_factory() as session:
        stock = await free_vpn_svc.available_count(session)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("free_claim", lang), callback_data="free:avira:claim")],
        *back_home_keyboard(lang).inline_keyboard,
    ])
    await answer_or_edit(
        callback,
        t("free_item_avira_detail", lang, stock=stock),
        keyboard,
    )


@router.callback_query(F.data == "free:avira:claim")
async def cb_free_avira_claim(callback: CallbackQuery, lang: str, session_factory):
    telegram_id = callback.from_user.id
    async with session_factory() as session:
        existing = await free_vpn_svc.get_user_claim(session, telegram_id)
        if existing is not None:
            await answer_or_edit(
                callback,
                t("free_already_claimed", lang, account=existing.account),
                back_home_keyboard(lang),
            )
            return
        row = await free_vpn_svc.claim(session, telegram_id)
    if row is None:
        await answer_or_edit(
            callback, t("free_out_of_stock", lang), back_home_keyboard(lang)
        )
        return
    await answer_or_edit(
        callback,
        t("free_claimed", lang, account=row.account),
        back_home_keyboard(lang),
    )
