"""PLAY POINT — wallet: view, deposit requests, withdrawal requests."""
from __future__ import annotations

from pathlib import Path

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.bot.handlers.common import answer_or_edit, notify_admins, notify_admins_with_photo
from app.bot.keyboards import (
    admin_request_keyboard,
    back_home_keyboard,
    home_keyboard,
    payment_method_keyboard,
    wallet_keyboard,
)
from app.i18n import t
from app.models import DepositRequest, PaymentMethod
from app.security import ValidationError, validate_reference
from app.services import payments as payments_svc
from app.services import proofs as proofs_svc
from app.services import wallet as wallet_svc
from app.services.users import InsufficientFundsError
from app.utils import is_valid_amount, money_str

router = Router()


class DepositStates(StatesGroup):
    method = State()
    amount = State()
    reference = State()
    screenshot = State()


class WithdrawStates(StatesGroup):
    method = State()
    amount = State()
    account = State()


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


@router.callback_query(F.data == "wallet:deposit")
async def cb_deposit_start(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    await state.set_state(DepositStates.method)
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⬇️ " + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:"),
        payment_method_keyboard(lang, methods, "dep"),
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
    data = await state.get_data()
    async with session_factory() as session:
        method = await session.get(PaymentMethod, int(data["method_id"]))
    await state.update_data(amount=str(amount))
    await state.set_state(DepositStates.reference)
    await message.answer(
        t("enter_payment_ref", lang, amount=money_str(amount), method=method.name,
            account=method.account_number)
    )


@router.message(DepositStates.reference)
async def deposit_reference(
    message: Message, lang: str, state: FSMContext,
):
    try:
        reference = validate_reference(message.text or "")
    except ValidationError:
        await message.answer(
            "❌ " + ("Invalid reference. Send the 8-10 character transaction ID "
                     "from bKash/Nagad (letters + digits)."
                     if lang == "en" else "ভুল রেফারেন্স। bKash/Nagad-এর ৮–১০ অক্ষরের "
                     "ট্রানজাকশন আইডি পাঠান (অক্ষর + সংখ্যা)।")
        )
        return
    await state.update_data(reference=reference)
    await state.set_state(DepositStates.screenshot)
    await message.answer(t("enter_payment_screenshot", lang))


@router.message(DepositStates.screenshot)
async def deposit_screenshot(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    # The deposit is created ONLY after the screenshot arrives (owner
    # order 30 Nov 22:28). Anything that is not a photo gets a re-prompt.
    if proofs_svc.pick_photo(message) is None:
        await message.answer(t("invalid_screenshot", lang))
        return
    data = await state.get_data()
    proofs_svc.discard_proof(data.get("proof_tmp"))
    try:
        tmp_path = await proofs_svc.download_proof(message.bot, message)
    except Exception:
        await message.answer(t("invalid_screenshot", lang))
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
    )


@router.callback_query(F.data == "wallet:withdraw")
async def cb_withdraw_start(callback: CallbackQuery, lang: str, session_factory, state: FSMContext):
    await state.set_state(WithdrawStates.method)
    async with session_factory() as session:
        methods = await payments_svc.list_payment_methods(session)
    if not methods:
        await state.clear()
        await answer_or_edit(callback, t("not_configured", lang), back_home_keyboard(lang))
        return
    await answer_or_edit(
        callback,
        "⬆️ " + ("Choose a payment method:" if lang == "en" else "পেমেন্ট মাধ্যম বেছে নিন:"),
        payment_method_keyboard(lang, methods, "wd"),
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


@router.message(WithdrawStates.amount)
async def withdraw_amount(message: Message, lang: str, state: FSMContext):
    amount = is_valid_amount(message.text or "")
    if amount is None:
        await message.answer(t("invalid_amount", lang))
        return
    if amount < payments_svc.MIN_WITHDRAWAL_BDT:
        await message.answer(t("withdraw_minimum", lang))
        return
    await state.update_data(amount=str(amount))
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
    if len(account) < 5 or len(account) > 32:
        await message.answer(
            "❌ " + ("Invalid account number." if lang == "en" else "ভুল অ্যাকাউন্ট নম্বর।")
        )
        return
    try:
        async with session_factory() as session:
            withdrawal = await payments_svc.create_withdrawal_request(
                session, db_user, int(data["method_id"]),
                amount=data["amount"], account_number=account,
            )
            method = await session.get(PaymentMethod, withdrawal.payment_method_id)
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
        t("withdraw_created", lang, amount=money_str(withdrawal.amount), account=account),
        reply_markup=home_keyboard(lang),
    )
    # The admin gets a DM for every new withdrawal — user, amount, method
    # and the FULL account number (they need it to send the money), with
    # Approve/Reject right in the DM. (Deposits and orders already did
    # this; withdrawals did not — owner order 1 Dec 2026.)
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
        message.bot, admin_text,
        reply_markup=admin_request_keyboard("wd", withdrawal.id),
    )
