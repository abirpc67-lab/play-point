"""PLAY POINT — dashboard menu: profile, activity, history, receipts,
announcements, help & support tickets."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message
from sqlalchemy import select

from app.bot.display import (
    activity_label,
    status_label,
    txn_kind_label,
)
from app.bot.handlers.common import answer_or_edit
from app.bot.keyboards import back_home_keyboard, home_keyboard
from app.i18n import lang_display, t
from app.models import ActivityLog, Announcement, Notification, Receipt, SupportTicket, Transaction
from app.services import wallet as wallet_svc
from app.utils import mask_account, money_str

router = Router()


class SupportStates(StatesGroup):
    subject = State()
    message = State()


@router.callback_query(F.data == "menu:profile")
async def cb_profile(callback: CallbackQuery, db_user, lang: str):
    text = t(
        "profile_text", lang,
        tid=db_user.telegram_id,
        name=db_user.first_name or db_user.username or "-",
        language=lang_display(db_user.language),
        status=status_label(db_user.status, lang),
        joined=db_user.created_at.strftime("%Y-%m-%d"),
    )
    await answer_or_edit(callback, text, back_home_keyboard(lang))


@router.callback_query(F.data == "menu:activity")
async def cb_activity(callback: CallbackQuery, db_user, lang: str, session_factory):
    async with session_factory() as session:
        rows = (await session.execute(
            select(ActivityLog)
            .where(ActivityLog.user_id == db_user.id)
            .order_by(ActivityLog.id.desc())
            .limit(10)
        )).scalars().all()
    if not rows:
        text = t("no_activity", lang)
    else:
        lines = [
            f"• {r.created_at.strftime('%m-%d %H:%M')} — {activity_label(r.action, lang)}"
            + (f": {r.details}" if r.details else "")
            for r in rows
        ]
        text = "📜 " + ("My Activity" if lang == "en" else "আমার কার্যকলাপ") + "\n\n" + "\n".join(lines)
    await answer_or_edit(callback, text, back_home_keyboard(lang))


@router.callback_query(F.data == "menu:txhistory")
async def cb_txhistory(callback: CallbackQuery, db_user, lang: str, session_factory):
    txns = []
    async with session_factory() as session:
        txns = await wallet_svc.list_transactions(session, db_user.id, limit=10)
    if not txns:
        text = t("no_transactions", lang)
    else:
        # Audit fix (4 Dec 2026): lines showed a positive amount with
        # no direction — the wallet's own convention is money IN = ⬇️,
        # OUT = ⬆️. Unknown kinds keep the neutral bullet.
        lines = []
        for x in txns:
            if x.kind in {"deposit", "sell", "sell_credit", "sell_release", "sell_pending", "refund"}:
                arrow = "⬇️"
            elif x.kind in {"buy", "withdrawal"}:
                arrow = "⬆️"
            else:
                arrow = "•"
            lines.append(
                f"{arrow} {x.transaction_id} — {txn_kind_label(x.kind, lang)} "
                f"{money_str(x.amount)} BDT ({status_label(x.status, lang)})"
            )
        title = "🧾 Transaction History" if lang == "en" else "🧾 লেনদেনের ইতিহাস"
        text = title + "\n\n" + "\n".join(lines)
    await answer_or_edit(callback, text, back_home_keyboard(lang))


@router.callback_query(F.data == "menu:receipts")
async def cb_receipts(callback: CallbackQuery, db_user, lang: str, session_factory):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup  # noqa: PLC0415
    async with session_factory() as session:
        rows = (await session.execute(
            select(Receipt)
            .where(Receipt.user_id == db_user.id)
            .order_by(Receipt.id.desc())
            .limit(10)
        )).scalars().all()
    if not rows:
        await answer_or_edit(callback, t("no_receipts", lang), back_home_keyboard(lang))
        return
    buttons = [[InlineKeyboardButton(
        text=f"📄 {r.receipt_number} — {money_str(r.amount)} BDT",
        callback_data=f"rcpt:{r.id}",
    )] for r in rows]
    buttons.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    await answer_or_edit(
        callback,
        "📄 " + ("Your receipts:" if lang == "en" else "আপনার রসিদ:"),
        InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("rcpt:"))
async def cb_receipt_send(callback: CallbackQuery, db_user, lang: str, session_factory):
    receipt_id = int(callback.data.split(":")[1])
    async with session_factory() as session:
        receipt = await session.get(Receipt, receipt_id)
    if receipt is None or receipt.user_id != db_user.id:
        await callback.answer(t("not_found", lang), show_alert=True)
        return
    await callback.answer()
    text = t(
        "receipt_ready", lang,
        receipt_id=receipt.receipt_number,
        amount=money_str(receipt.amount),
        date=receipt.issued_at.strftime("%Y-%m-%d %H:%M"),
    )
    if receipt.pdf_path:
        try:
            await callback.message.answer_document(
                FSInputFile(receipt.pdf_path), caption=text
            )
            return
        except Exception:
            pass
    await callback.message.answer(text)


@router.callback_query(F.data == "menu:announcements")
async def cb_announcements(callback: CallbackQuery, lang: str, session_factory):
    async with session_factory() as session:
        rows = (await session.execute(
            select(Announcement)
            .where(Announcement.is_active.is_(True))
            .order_by(Announcement.id.desc())
            .limit(10)
        )).scalars().all()
    if not rows:
        text = t("announcements_empty", lang)
    else:
        text = "📢 " + ("Announcements" if lang == "en" else "ঘোষণা") + "\n\n" + "\n\n".join(
            f"📌 {a.title}\n{a.body}" for a in rows
        )
    await answer_or_edit(callback, text, back_home_keyboard(lang))


@router.callback_query(F.data == "menu:help")
async def cb_help(callback: CallbackQuery, lang: str):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup  # noqa: PLC0415
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🎫 Open Support Ticket" if lang == "en" else "🎫 সাপোর্ট টিকিট খুলুন",
            callback_data="support:new",
        )],
        [
            InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ],
    ])
    await answer_or_edit(callback, t("help_text", lang), keyboard)


@router.callback_query(F.data == "support:new")
async def cb_support_new(callback: CallbackQuery, lang: str, state: FSMContext):
    await state.set_state(SupportStates.subject)
    await answer_or_edit(
        callback,
        "✍️ " + ("Write the ticket subject:" if lang == "en" else "টিকিটের বিষয় লিখুন:"),
        # Audit fix (4 Dec 2026): this prompt had no keyboard — a user
        # who opened a ticket by mistake could only exit via /start.
        back_home_keyboard(lang),
    )


@router.message(SupportStates.subject)
async def support_subject(message: Message, lang: str, state: FSMContext):
    # Audit fix (4 Dec 2026): a photo/sticker crashed on
    # message.text.strip() (None) and left the user stuck in state
    # with no reply. Non-text re-prompts instead.
    subject = (message.text or "").strip()
    if not subject:
        await message.answer(
            "✍️ " + ("Write the ticket subject:" if lang == "en" else "টিকিটের বিষয় লিখুন:"),
            reply_markup=back_home_keyboard(lang),
        )
        return
    await state.update_data(subject=subject[:128])
    await state.set_state(SupportStates.message)
    await message.answer(
        "✍️ " + ("Now describe the problem:" if lang == "en" else "এখন সমস্যাটি বিস্তারিত লিখুন:"),
        reply_markup=back_home_keyboard(lang),
    )


@router.message(SupportStates.message)
async def support_message(
    message: Message, db_user, lang: str, session_factory, state: FSMContext,
):
    body = (message.text or "").strip()
    if not body:
        await message.answer(
            "✍️ " + ("Now describe the problem:" if lang == "en" else "এখন সমস্যাটি বিস্তারিত লিখুন:"),
            reply_markup=back_home_keyboard(lang),
        )
        return
    data = await state.get_data()
    async with session_factory() as session:
        session.add(SupportTicket(
            user_id=db_user.id,
            subject=data.get("subject", "Support"),
            message=body[:1000],
        ))
        await session.commit()
    await state.clear()
    await message.answer(t("support_open", lang), reply_markup=home_keyboard(lang))
