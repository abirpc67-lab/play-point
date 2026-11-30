"""PLAY POINT — fallback for unrecognised messages (registered last)."""
from __future__ import annotations

from aiogram import Router
from aiogram.types import Message

from app.bot.keyboards import home_keyboard
from app.i18n import t

router = Router()


@router.message()
async def fallback(message: Message, lang: str):
    if message.text and message.text.startswith("/"):
        await message.answer(t("unknown", lang), reply_markup=home_keyboard(lang))
    elif message.text:
        await message.answer(t("unknown", lang), reply_markup=home_keyboard(lang))
