"""PLAY POINT — Free Items menu.

Owner order 30 Nov 18:35: new dashboard button "🎁 Free Items".
First item: Proton VPN — Free 1 Month. Tapping it shows the offer and a
Contact Admin button — the user messages the admin to get it. No order,
no price, no claim code or link is invented here.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import free_items_keyboard, order_created_keyboard
from app.i18n import t

router = Router()


@router.callback_query(F.data == "menu:free_items")
async def cb_free_items_menu(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.clear()
    await answer_or_edit(
        callback,
        "🎁 " + t("choose_free_item", lang),
        free_items_keyboard(lang),
    )


@router.callback_query(F.data == "free:proton_vpn")
async def cb_free_proton_vpn(callback: CallbackQuery, lang: str):
    await answer_or_edit(
        callback,
        t("free_item_proton_vpn_detail", lang),
        order_created_keyboard(lang),
    )
