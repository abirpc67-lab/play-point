"""PLAY POINT — payment methods list (user view)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import back_home_keyboard
from app.i18n import t
from app.services import payments as payments_svc
from app.utils import mask_account

router = Router()


@router.callback_query(F.data == "menu:paymethods")
async def cb_paymethods(callback: CallbackQuery, lang: str, session_factory):
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
    if not methods:
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    lines = []
    for m in methods:
        lines.append(
            f"💳 {m.name}\n"
            f"   👤 {m.account_name or '-'}\n"
            f"   🔢 {mask_account(m.account_number)}\n"
            f"   📝 {m.instructions or '-'}"
        )
    title = "💳 Payment Methods" if lang == "en" else "💳 পেমেন্ট মাধ্যম"
    await answer_or_edit(callback, title + "\n\n" + "\n\n".join(lines), back_home_keyboard(lang))
