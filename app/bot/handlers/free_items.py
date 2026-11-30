"""PLAY POINT — Free Items menu (Avira link flow).

Owner order 30 Nov 19:12: link flow — the bot gives the user Avira's
official 92-day Prime trial link; the user completes the signup on
Avira's page (email -> activation mail -> Accept and install -> password
-> download). Full auto-submit from the bot is impossible: Avira's form
has reCAPTCHA and the VM egress proxy blocks headless browsers (tested
30 Nov 19:05-19:15). The stock system (FreeVpnStock table + free_vpn
service) stays dormant in the background and can be re-enabled if the
owner stocks accounts later.
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import back_home_keyboard, free_items_keyboard
from app.i18n import t

AVIRA_TRIAL_URL = "https://campaigns.avira.com/en/crm/trial/prime-trial-3m"

router = Router()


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
