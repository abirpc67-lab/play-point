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
    # Referral payload: /start ref_<telegram_id> — parse it BEFORE the
    # join gate (audit fix 4 Dec 2026): the gate used to return before
    # this block ran, so every referred user lost their referrer.
    referrer_id = None
    if command.args and command.args.startswith("ref_"):
        try:
            referrer_id = int(command.args[4:])
        except ValueError:
            referrer_id = None
    # Force-join gate: new and returning users must join the groups
    # and pass Verify before they see the dashboard.
    if await needs_join_verification(db_user):
        if referrer_id:
            # Stash it — Verify applies it once the user is in.
            await state.update_data(pending_referrer_id=referrer_id)
        await show_join_screen(message, lang)
        return
    if referrer_id:
        async with session_factory() as session:
            await users_svc.apply_referral(session, db_user.telegram_id, referrer_id)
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
    # Home abandons any unconfirmed screenshot (same as the buy/sell
    # menu handlers) so no orphan tmp_*.jpg is left behind.
    from app.services import proofs as proofs_svc  # noqa: PLC0415

    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    if await needs_join_verification(db_user):
        await show_join_screen(callback, lang)
        return
    await render_dashboard(callback, session_factory, db_user, lang)


@router.callback_query(F.data == "nav:back")
async def cb_back(callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext):
    """Back (audit fix, 4 Dec 2026): this used to be byte-for-byte
    identical to Home — every Back button in buy/sell/free wiped the
    whole flow and dumped the user on the dashboard, so a mid-buy
    Back meant restarting from the menu and re-typing everything.
    Back now returns to the current flow's MENU (buy categories /
    sell menu / Free Items) — the FSM state is still cleared, so the
    flow restarts cleanly from its menu instead of the dashboard.
    A full per-step Back (previous step inside the flow) is still
    open work; menu-level Back is the safe step that fits the
    existing menu handlers, which clear state themselves."""
    from app.services import proofs as proofs_svc  # noqa: PLC0415

    current = await state.get_state() or ""
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.clear()
    if await needs_join_verification(db_user):
        await show_join_screen(callback, lang)
        return
    if current.startswith("BuyStates"):
        from app.bot.handlers.buy import cb_buy_menu  # noqa: PLC0415

        await cb_buy_menu(callback, lang, session_factory, state)
        return
    if current.startswith("SellStates"):
        from app.bot.handlers.sell import cb_sell_menu  # noqa: PLC0415

        await cb_sell_menu(callback, lang, state)
        return
    if current.startswith("FreeAccountStates"):
        from app.bot.handlers.free_items import cb_free_items_menu  # noqa: PLC0415

        await cb_free_items_menu(callback, lang, state)
        return
    if current.startswith(("DepositStates", "WithdrawStates", "WalletSetupStates")):
        # Audit fix (4 Dec 2026, second pass): Back from a deposit /
        # withdraw / wallet-setup step returns to the Wallet menu.
        from app.bot.handlers.wallet import cb_wallet  # noqa: PLC0415

        await cb_wallet(callback, db_user, lang, session_factory, state)
        return
    await render_dashboard(callback, session_factory, db_user, lang)


@router.callback_query(F.data == "menu:language")
async def cb_menu_language(callback: CallbackQuery, lang: str):
    await answer_or_edit(callback, t("choose_language", lang), language_keyboard())
