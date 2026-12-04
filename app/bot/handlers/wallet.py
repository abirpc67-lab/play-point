"""PLAY POINT — wallet: view, deposit requests, withdrawal requests."""
from __future__ import annotations

from pathlib import Path

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.handlers.common import answer_or_edit, notify_admins, notify_admins_with_photo
from app.bot.keyboards import (
    admin_request_keyboard,
    back_home_keyboard,
    home_keyboard,
    payment_method_keyboard,
    wallet_keyboard,
)
from app.i18n import t
from app.models import DepositRequest, PaymentMethod, WithdrawalRequest
from app.security import ValidationError, validate_reference
from app.services import payments as payments_svc
from app.services import payout_accounts as payout_svc
from app.services import proofs as proofs_svc
from app.services import users as users_svc
from app.services import wallet as wallet_svc
from app.services.users import InsufficientFundsError
from app.utils import is_valid_amount, money_str
from sqlalchemy import select

router = Router()


async def last_method_id(session, user_id: int) -> int | None:
    """The user's most recently used payment method (deposit or
    withdrawal) — shown ✅ first so they don't have to pick again
    (smart batch 2 #27). Compared by created_at: deposit and
    withdrawal ids live in different tables and cannot be compared."""
    from datetime import datetime  # noqa: PLC0415

    dep = (await session.execute(
        select(DepositRequest).where(DepositRequest.user_id == user_id)
        .order_by(DepositRequest.created_at.desc(), DepositRequest.id.desc())
        .limit(1))).scalar_one_or_none()
    wd = (await session.execute(
        select(WithdrawalRequest).where(WithdrawalRequest.user_id == user_id)
        .order_by(WithdrawalRequest.created_at.desc(), WithdrawalRequest.id.desc())
        .limit(1))).scalar_one_or_none()
    if dep is None and wd is None:
        return None
    if dep is None:
        return wd.payment_method_id
    if wd is None:
        return dep.payment_method_id
    dep_at = dep.created_at or datetime.min
    wd_at = wd.created_at or datetime.min
    # SQLite returns naive datetimes; in-memory rows are aware — strip
    # tzinfo from both (all values are UTC) before comparing.
    dep_at = dep_at.replace(tzinfo=None)
    wd_at = wd_at.replace(tzinfo=None)
    return dep.payment_method_id if dep_at >= wd_at else wd.payment_method_id


async def _last_method_for_tid(session, telegram_id: int) -> int | None:
    db_user = await users_svc.get_user_by_telegram(session, telegram_id)
    if db_user is None:
        return None
    return await last_method_id(session, db_user.id)


class DepositStates(StatesGroup):
    method = State()
    amount = State()
    reference = State()
    screenshot = State()


class WithdrawStates(StatesGroup):
    method = State()
    amount = State()
    account = State()
    confirm_saved = State()


class WalletSetupStates(StatesGroup):
    """One-time wallet setup: save the payout number per method."""
    number = State()


@router.callback_query(F.data == "menu:wallet")
async def cb_wallet(callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext):
    await state.clear()
    async with session_factory() as session:
        summary = await wallet_svc.wallet_summary(session, db_user.id)
    text = t(
        "wallet_title", lang,
        balance=summary["available_str"],
        pending=summary["pending_str"],
        credits=money_str(summary["total_credits"]),
        debits=money_str(summary["total_debits"]),
    )
    await answer_or_edit(callback, text, wallet_keyboard(lang))


@router.callback_query(F.data == "wallet:setup")
async def cb_wallet_setup(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    """One-time wallet setup (owner order 1 Dec 2026): the user saves
    their payout number once per method; withdrawals then use it."""
    await state.clear()
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
        last = await _last_method_for_tid(session, callback.from_user.id)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "💳 " + t("wallet_setup_intro", lang)
        + "\n\n" + t("wallet_setup_pick_method", lang),
        payment_method_keyboard(lang, methods, "wsetup", last),
    )


@router.callback_query(F.data.startswith("wsetup:m:"))
async def cb_wallet_setup_method(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    method_id = int(callback.data.split(":")[2])
    await state.update_data(method_id=method_id)
    await state.set_state(WalletSetupStates.number)
    async with session_factory() as session:
        method = await session.get(PaymentMethod, method_id)
        saved = await payout_svc.get_account(session, db_user.id, method_id)
    if saved is not None:
        await answer_or_edit(
            callback,
            t("wallet_setup_current", lang,
              method=method.name if method else "-", account=saved.account_number),
            back_home_keyboard(lang),
        )
        return
    await answer_or_edit(
        callback,
        t("wallet_setup_enter_number", lang, method=method.name if method else "-")
        + "\n\n" + t("withdraw_number_warning", lang),
        back_home_keyboard(lang),
    )


@router.message(WalletSetupStates.number)
async def msg_wallet_setup_number(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    account = (message.text or "").strip()
    try:
        async with session_factory() as session:
            saved = await payout_svc.set_account(
                session, db_user.id, int(data["method_id"]), account,
            )
            method = await session.get(PaymentMethod, saved.payment_method_id)
    except ValidationError:
        await message.answer(
            "❌ " + ("Invalid account number." if lang == "en" else "ভুল অ্যাকাউন্ট নম্বর।")
        )
        return
    await state.clear()
    await message.answer(
        t("wallet_setup_saved", lang,
          method=method.name if method else "-", account=saved.account_number),
        reply_markup=home_keyboard(lang),
    )


@router.callback_query(F.data == "wallet:deposit")
async def cb_deposit_start(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    # Audit fix (4 Dec 2026): data from an abandoned deposit (amount /
    # reference) used to linger until overwritten — clear it on entry.
    await state.clear()
    await state.set_state(DepositStates.method)
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
        last = await _last_method_for_tid(session, callback.from_user.id)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⬇️ " + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:"),
        payment_method_keyboard(lang, methods, "dep", last),
    )


@router.callback_query(F.data.startswith("dep:m:"), StateFilter(DepositStates.method))
async def cb_deposit_method(callback: CallbackQuery, lang: str, state: FSMContext):
    method_id = int(callback.data.split(":")[2])
    await state.update_data(method_id=method_id)
    await state.set_state(DepositStates.amount)
    await answer_or_edit(callback, t("enter_deposit_amount", lang), back_home_keyboard(lang))


@router.message(DepositStates.amount)
async def deposit_amount(message: Message, lang: str, state: FSMContext, session_factory):
    amount = is_valid_amount(message.text or "")
    if amount is None:
        await message.answer(t("invalid_amount", lang))
        return
    if amount < payments_svc.MIN_DEPOSIT_BDT:
        await message.answer(t("deposit_minimum", lang))
        return
    data = await state.get_data()
    async with session_factory() as session:
        method = await session.get(PaymentMethod, int(data["method_id"]))
    await state.update_data(amount=str(amount))
    await state.set_state(DepositStates.reference)
    await message.answer(
        t("enter_payment_ref", lang, amount=money_str(amount), method=method.name,
            account=method.account_number),
        # Audit fix (4 Dec 2026): this ask had no keyboard — no Back,
        # no Home, only /start got the user out.
        reply_markup=back_home_keyboard(lang),
    )


@router.message(DepositStates.reference)
async def deposit_reference(
    message: Message, lang: str, state: FSMContext, session_factory,
):
    from app.services import payments as payments_svc  # noqa: PLC0415
    try:
        reference = validate_reference(message.text or "")
    except ValidationError:
        await message.answer(
            "❌ " + ("Invalid reference. Send the 8-10 character transaction ID "
                     "from bKash/Nagad (letters + digits)."
                     if lang == "en" else "ভুল রেফারেন্স। bKash/Nagad-এর ৮–১০ অক্ষরের "
                     "ট্রানজাকশন আইডি পাঠান (অক্ষর + সংখ্যা)।"),
            reply_markup=back_home_keyboard(lang),
        )
        return
    # Smart batch 4 #41 — same duplicate-TrxID warning as the buy flow.
    async with session_factory() as session:
        if await payments_svc.reference_used(session, reference):
            await message.answer(t("duplicate_reference_warning", lang))
    await state.update_data(reference=reference)
    await state.set_state(DepositStates.screenshot)
    await message.answer(
        t("enter_payment_screenshot", lang),
        # Audit fix (4 Dec 2026): this ask had no keyboard — no Back,
        # no Home, only /start got the user out.
        reply_markup=back_home_keyboard(lang),
    )


@router.message(DepositStates.screenshot)
async def deposit_screenshot(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    # The deposit is created ONLY after the screenshot arrives (owner
    # order 30 Nov 22:28). Anything that is not a photo gets a re-prompt.
    if proofs_svc.pick_photo(message) is None:
        await message.answer(t("invalid_screenshot", lang), reply_markup=back_home_keyboard(lang))
        return
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    try:
        tmp_path = await proofs_svc.download_proof(message.bot, message)
    except Exception:
        await message.answer(t("invalid_screenshot", lang), reply_markup=back_home_keyboard(lang))
        return
    try:
        async with session_factory() as session:
            deposit = await payments_svc.create_deposit_request(
                session, db_user, int(data["method_id"]),
                amount=data["amount"], reference=data["reference"],
            )
            method = await session.get(PaymentMethod, int(data["method_id"]))
    except ValidationError as exc:
        proofs_svc.discard_proof(tmp_path)
        await state.clear()
        await message.answer(f"❌ {exc}", reply_markup=home_keyboard(lang))
        return
    # The deposit exists now — move the screenshot to its final name and
    # record it (same fallback as buy orders: keep the temp filename
    # rather than silently losing the screenshot).
    proof_name = Path(tmp_path).name
    try:
        proof_name = proofs_svc.finalize_proof(tmp_path, "deposit", deposit.id)
    except Exception:
        pass
    async with session_factory() as session:
        db_deposit = await session.get(DepositRequest, deposit.id)
        if db_deposit is not None:
            db_deposit.payment_proof_path = proof_name
            await session.commit()
    await state.clear()
    await message.answer(
        t("deposit_created", lang, amount=money_str(deposit.amount), method=method.name),
        reply_markup=home_keyboard(lang),
    )
    # The admin gets a DM for every new deposit — user, amount, method,
    # reference and status, with Approve/Reject right in the DM, plus the
    # payment screenshot photo.
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        "💰 New deposit request!\n"
        f"👤 User: {name} (@{db_user.username or '-'})\n"
        f"💰 Amount: {money_str(deposit.amount)} BDT\n"
        f"💳 Method: {method.name}\n"
        f"🧾 Reference: {deposit.payment_reference or '-'}\n"
        "📌 Status: Pending\n"
        "📷 Payment screenshot attached."
    )
    await notify_admins_with_photo(
        message.bot, proofs_svc.proof_dir() / proof_name, admin_text,
        reply_markup=admin_request_keyboard("dep", deposit.id),
        session_factory=session_factory,
    )


@router.callback_query(F.data == "wallet:withdraw")
async def cb_withdraw_start(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    # Audit fix (4 Dec 2026): data from an abandoned withdrawal
    # (amount / account) used to linger until overwritten.
    await state.clear()
    await state.set_state(WithdrawStates.method)
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
        last = await _last_method_for_tid(session, callback.from_user.id)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⬆️ " + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:"),
        payment_method_keyboard(lang, methods, "wd", last),
    )


@router.callback_query(F.data.startswith("wd:m:"), StateFilter(WithdrawStates.method))
async def cb_withdraw_method(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    method_id = int(callback.data.split(":")[2])
    await state.update_data(method_id=method_id)
    await state.set_state(WithdrawStates.amount)
    async with session_factory() as session:
        summary = await wallet_svc.wallet_summary(session, db_user.id)
    await answer_or_edit(
        callback,
        t("enter_withdraw_amount", lang, balance=summary["available_str"])
        + "\n\n" + t("withdraw_time_notice", lang),
        back_home_keyboard(lang),
    )


async def _create_withdrawal(session_factory, db_user, method_id, amount, account):
    """Create the withdrawal request; returns (withdrawal, method).
    Raises InsufficientFundsError / ValidationError like the service."""
    async with session_factory() as session:
        withdrawal = await payments_svc.create_withdrawal_request(
            session, db_user, method_id, amount=amount, account_number=account,
        )
        method = await session.get(PaymentMethod, withdrawal.payment_method_id)
    return withdrawal, method


async def _announce_withdrawal(bot, db_user, withdrawal, method, account, session_factory=None):
    """Admin DM for a new withdrawal — user, amount, method and the FULL
    account number (they need it to send the money), with Approve/Reject."""
    name = db_user.first_name or db_user.username or "-"
    admin_text = (
        "⬆️ New withdrawal request!\n"
        f"👤 User: {name} (@{db_user.username or '-'})\n"
        f"💰 Amount: {money_str(withdrawal.amount)} BDT\n"
        f"💳 Method: {method.name if method else '-'}\n"
        f"🔢 Account: {account}\n"
        "📌 Status: Pending"
    )
    await notify_admins(
        bot, admin_text, session_factory=session_factory,
        reply_markup=admin_request_keyboard("wd", withdrawal.id),
    )


@router.message(WithdrawStates.amount)
async def withdraw_amount(message: Message, db_user, lang: str, session_factory, state: FSMContext):
    amount = is_valid_amount(message.text or "")
    if amount is None:
        await message.answer(t("invalid_amount", lang))
        return
    if amount < payments_svc.MIN_WITHDRAWAL_BDT:
        await message.answer(t("withdraw_minimum", lang))
        return
    # Audit fix (4 Dec 2026): the balance was only checked inside
    # _create_withdrawal — AFTER the user had typed the amount AND the
    # account number (or confirmed the saved number). Fail fast here.
    async with session_factory() as session:
        summary = await wallet_svc.wallet_summary(session, db_user.id)
    if amount > summary["available"]:
        await message.answer(
            t("insufficient_balance", lang, balance=summary["available_str"]))
        return
    await state.update_data(amount=str(amount))
    data = await state.get_data()
    # Saved number? Use it — the user set it up once in the Wallet menu
    # and does not type it again (owner order 1 Dec 2026).
    async with session_factory() as session:
        saved = await payout_svc.get_account(session, db_user.id, int(data["method_id"]))
        method = await session.get(PaymentMethod, int(data["method_id"]))
    if saved is not None:
        await state.set_state(WithdrawStates.confirm_saved)
        await message.answer(
            t("withdraw_saved_number", lang,
              method=method.name if method else "-", account=saved.account_number),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text=t("withdraw_confirm_number", lang),
                    callback_data="wd:confirm_saved"),
                InlineKeyboardButton(
                    text=t("withdraw_change_number", lang),
                    callback_data="wd:change_number"),
            ], [
                # Audit fix (4 Dec 2026): this prompt had no way out —
                # aborting required /start.
                InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
                InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
            ]]),
        )
        return
    await state.set_state(WithdrawStates.account)
    await message.answer(
        "🔢 " + ("Send the account number to receive the money:"
                  if lang == "en" else "টাকা পাওয়ার অ্যাকাউন্ট নম্বরটি পাঠান:")
        + "\n\n" + t("withdraw_number_warning", lang)
    )


@router.message(WithdrawStates.account)
async def withdraw_account(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    account = (message.text or "").strip()
    # Audit fix (4 Dec 2026): validate the format BEFORE creating the
    # withdrawal — "abcde" used to be accepted, saved, and announced
    # to the admin as the payout number.
    async with session_factory() as session:
        method = await session.get(PaymentMethod, int(data["method_id"]))
    try:
        payout_svc.validate_account_number(method.name if method else None, account)
    except ValidationError:
        await message.answer(
            "❌ " + ("Invalid account number." if lang == "en" else "ভুল অ্যাকাউন্ট নম্বর।")
        )
        return
    try:
        withdrawal, method = await _create_withdrawal(
            session_factory, db_user, int(data["method_id"]), data["amount"], account,
        )
    except InsufficientFundsError:
        await state.clear()
        async with session_factory() as session:
            summary = await wallet_svc.wallet_summary(session, db_user.id)
        await message.answer(
            t("insufficient_balance", lang, balance=summary["available_str"]),
            reply_markup=home_keyboard(lang),
        )
        return
    except ValidationError as exc:
        await state.clear()
        await message.answer(f"❌ {exc}", reply_markup=home_keyboard(lang))
        return
    await state.clear()
    await message.answer(
        t("withdraw_created", lang, amount=money_str(withdrawal.amount), account=account)
        + "\n\n" + t("withdraw_number_saved", lang),
        reply_markup=home_keyboard(lang),
    )
    # Save the number for next time (one-time wallet setup) — must never
    # break the withdrawal, so failures are swallowed.
    try:
        async with session_factory() as session:
            await payout_svc.set_account(
                session, db_user.id, int(data["method_id"]), account,
            )
    except Exception:
        pass
    await _announce_withdrawal(message.bot, db_user, withdrawal, method, account, session_factory)


@router.callback_query(F.data == "wd:confirm_saved", StateFilter(WithdrawStates.confirm_saved))
async def cb_withdraw_confirm_saved(
    callback: CallbackQuery, db_user, lang: str, session_factory, state: FSMContext,
):
    data = await state.get_data()
    try:
        async with session_factory() as session:
            saved = await payout_svc.get_account(session, db_user.id, int(data["method_id"]))
        if saved is None:
            # Saved number vanished — fall back to typing it.
            await state.set_state(WithdrawStates.account)
            await answer_or_edit(
                callback,
                "🔢 " + ("Send the account number to receive the money:"
                          if lang == "en" else "টাকা পাওয়ার অ্যাকাউন্ট নম্বরটি পাঠান:")
                + "\n\n" + t("withdraw_number_warning", lang),
                back_home_keyboard(lang),
            )
            return
        withdrawal, method = await _create_withdrawal(
            session_factory, db_user, int(data["method_id"]),
            data["amount"], saved.account_number,
        )
    except InsufficientFundsError:
        await state.clear()
        async with session_factory() as session:
            summary = await wallet_svc.wallet_summary(session, db_user.id)
        await answer_or_edit(
            callback,
            t("insufficient_balance", lang, balance=summary["available_str"]),
            home_keyboard(lang),
        )
        return
    except ValidationError as exc:
        await state.clear()
        await answer_or_edit(callback, f"❌ {exc}", home_keyboard(lang))
        return
    await state.clear()
    await answer_or_edit(
        callback,
        t("withdraw_created", lang,
          amount=money_str(withdrawal.amount), account=saved.account_number),
        home_keyboard(lang),
    )
    await _announce_withdrawal(callback.bot, db_user, withdrawal, method, saved.account_number, session_factory)


@router.callback_query(F.data == "wd:change_number", StateFilter(WithdrawStates.confirm_saved))
async def cb_withdraw_change_number(
    callback: CallbackQuery, lang: str, state: FSMContext,
):
    await state.set_state(WithdrawStates.account)
    await answer_or_edit(
        callback,
        "🔢 " + ("Send the account number to receive the money:"
                  if lang == "en" else "টাকা পাওয়ার অ্যাকাউন্ট নম্বরটি পাঠান:")
        + "\n\n" + t("withdraw_number_warning", lang),
        back_home_keyboard(lang),
    )


# ---------------------------------------------------------------- stale taps
# Audit fix (4 Dec 2026): FSM state is in-memory, so after a bot restart
# every state-guarded button (dep:m:, wd:m:, wd:confirm_saved,
# wd:change_number) matches no handler and spins forever. These
# unfiltered fallbacks are registered AFTER the filtered handlers, so
# they only fire when the state is gone — the user gets a clear
# "old session" answer instead of silence. (A persistent FSM store
# would fix the root cause, but needs Redis — not available here.)
@router.callback_query(F.data.startswith("dep:m:"))
async def cb_deposit_method_stale(callback: CallbackQuery, lang: str):
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.callback_query(F.data.startswith("wd:m:"))
async def cb_withdraw_method_stale(callback: CallbackQuery, lang: str):
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.callback_query(F.data == "wd:confirm_saved")
async def cb_withdraw_confirm_saved_stale(callback: CallbackQuery, lang: str):
    await callback.answer(t("session_expired", lang), show_alert=True)


@router.callback_query(F.data == "wd:change_number")
async def cb_withdraw_change_number_stale(callback: CallbackQuery, lang: str):
    await callback.answer(t("session_expired", lang), show_alert=True)
