"""PLAY POINT — /start, /help, /language, navigation."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.bot.handlers.common import answer_or_edit, render_dashboard
from app.bot.handlers.join import needs_join_verification, show_join_screen
from app.bot.keyboards import back_home_keyboard, home_keyboard, language_keyboard
from app.i18n import t
from app.services import users as users_svc

router = Router()


@router.message(Command("start"))
async def cmd_start(
    message: Message, command: CommandObject, db_user, lang: str,
    session_factory, state: FSMContext, user_created: bool = False,
):
    await state.clear()
    # Force-join gate: new and returning users must join the groups
    # and pass Verify before they see the dashboard.
    if await needs_join_verification(db_user):
        await show_join_screen(message, lang)
        return
    # Referral payload: /start ref_<telegram_id>
    referrer_id = None
    if command.args and command.args.startswith("ref_"):
        try:
            referrer_id = int(command.args[4:])
        except ValueError:
            referrer_id = None
    if referrer_id:
        async with session_factory() as session:
            user = await users_svc.get_user_by_telegram(session, db_user.telegram_id)
            if user is not None and user.referrer_id is None:
                from app.models import Referral  # noqa: PLC0415
                ref_user = await users_svc.get_user_by_telegram(session, referrer_id)
                if ref_user is not None and ref_user.id != user.id:
                    user.referrer_id = ref_user.id
                    session.add(Referral(referrer_id=ref_user.id, referred_id=user.id))
                    await session.commit()
    if not user_created:
        # Returning user — straight to the dashboard.
        await render_dashboard(message, session_factory, db_user, lang)
        return
    await message.answer(t("welcome", lang), reply_markup=language_keyboard())


@router.message(Command("help"))
async def cmd_help(message: Message, lang: str):
    await message.answer(t("help_text", lang), reply_markup=home_keyboard(lang))


@router.message(Command("language"))
async def cmd_language(message: Message, lang: str):
    await message.answer(t("choose_language", lang), reply_markup=language_keyboard())


@router.callback_query(F.data.startswith("lang:"))
async def cb_language(
    callback: CallbackQuery, db_user, session_factory, state: FSMContext,
):
    lang = callback.data.split(":", 1)[1]
    if lang not in ("bn", "en"):
        await callback.answer()
        return
    async with session_factory() as session:
        user = await users_svc.get_user_by_telegram(session, db_user.telegram_id)
        if user is not None:
            await users_svc.set_language(session, user, lang)
    await callback.answer(t("language_set", lang))
    if await needs_join_verification(db_user):
        await show_join_screen(callback, lang)
        return
    await render_dashboard(callback, session_factory, db_user, lang)


@router.callback_query(F.data == "nav:home")
async def cb_home(callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext):
    await state.clear()
    if await needs_join_verification(db_user):
        await show_join_screen(callback, lang)
        return
    await render_dashboard(callback, session_factory, db_user, lang)


@router.callback_query(F.data == "nav:back")
async def cb_back(callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext):
    await state.clear()
    if await needs_join_verification(db_user):
        await show_join_screen(callback, lang)
        return
    await render_dashboard(callback, session_factory, db_user, lang)


@router.callback_query(F.data == "menu:language")
async def cb_menu_language(callback: CallbackQuery, lang: str):
    await answer_or_edit(callback, t("choose_language", lang), language_keyboard())
