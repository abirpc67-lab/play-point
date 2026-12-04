"""PLAY POINT — fallback for unrecognised messages (registered last)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.types import Message

from app.bot.keyboards import home_keyboard
from app.i18n import t

router = Router()


@router.message(F.chat.type == "private")
async def fallback(message: Message, lang: str):
    # Audit fix (4 Dec 2026): this catch-all had no chat-type filter —
    # an ordinary group message would get a "did not understand" reply
    # with a Home keyboard IN the group.
    if message.text and message.text.startswith("/"):
        await message.answer(t("unknown", lang), reply_markup=home_keyboard(lang))
    elif message.text:
        await message.answer(t("unknown", lang), reply_markup=home_keyboard(lang))
