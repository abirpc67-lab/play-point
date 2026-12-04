"""PLAY POINT — shared handler helpers."""
from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.keyboards import dashboard_keyboard
from app.config import get_settings
from app.i18n import t
from app.services import wallet as wallet_svc


async def ask_user_for_code(bot, user, req) -> None:
    """Ask a user for the login code the admin requested (free account).

    Sends the code-type label + admin note in the user's language, with
    a 'Send code' button that opens the code-capture state. Best-effort
    — a failed send never raises."""
    lang = user.language or "en"
    type_label = t(f"free_code_type_{req.code_type or 'otp'}", lang)
    note_line = (
        t("free_code_ask_note", lang, note=req.code_note) if req.code_note else ""
    )
    text = t(
        "free_code_ask", lang, email=req.email,
        type_label=type_label, note_line=note_line,
    )
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text=t("free_code_button", lang),
            callback_data=f"free:pp:send_code:{req.id}",
        ),
    ]])
    try:
        await bot.send_message(user.telegram_id, text, reply_markup=keyboard)
    except Exception:
        pass


async def ask_user_for_new_password(bot, user, req) -> None:
    """Auto-reply when the admin marks the password incorrect: ask the
    user to reset (Forgot password) and send the NEW password, with a
    'Send new password' button. Best-effort — never raises."""
    lang = user.language or "en"
    text = t("free_password_wrong_user", lang)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text=t("free_new_password_button", lang),
            callback_data=f"free:pp:new_password:{req.id}",
        ),
    ]])
    try:
        await bot.send_message(user.telegram_id, text, reply_markup=keyboard)
    except Exception:
        pass


async def _notify_admin_ids(session_factory=None) -> set[int]:
    """Who gets admin DMs: the env ADMIN_IDS plus every admin in the
    admins table (owner order 1 Dec 2026 — Faihan must get order DMs
    too). Without a session_factory, falls back to the env list only.
    Any failure here falls back to the env list — a notification must
    never break the order that triggered it."""
    ids = set(get_settings().admin_ids)
    if session_factory is None:
        return ids
    try:
        from app.services import admin as admin_svc  # noqa: PLC0415 — lazy, avoids a cycle
        async with session_factory() as session:
            ids |= await admin_svc.admin_telegram_ids(session)
    except Exception:
        pass
    return ids


async def notify_admins(bot, text: str, reply_markup: InlineKeyboardMarkup | None = None,
                        session_factory=None) -> None:
    """DM every admin. A notification failure is swallowed — it must never
    break the order that triggered it."""
    for admin_id in await _notify_admin_ids(session_factory):
        try:
            if reply_markup is None:
                await bot.send_message(admin_id, text)
            else:
                await bot.send_message(admin_id, text, reply_markup=reply_markup)
        except Exception:
            pass


async def notify_admins_with_photo(
    bot, photo_path, caption: str, reply_markup: InlineKeyboardMarkup | None = None,
    session_factory=None,
) -> None:
    """DM every admin the payment screenshot + caption. Falls back to a
    plain text DM when the photo cannot be sent (missing file, or a bot
    object without send_photo, as in tests) — the notification must never
    break the order that triggered it."""
    from aiogram.types import FSInputFile  # noqa: PLC0415

    for admin_id in await _notify_admin_ids(session_factory):
        try:
            await bot.send_photo(
                admin_id, FSInputFile(str(photo_path)),
                caption=caption, reply_markup=reply_markup,
            )
        except Exception:
            try:
                await bot.send_message(admin_id, caption, reply_markup=reply_markup)
            except Exception:
                pass


def user_dm_url(username: str | None, telegram_id: int) -> str:
    """Link that opens a DM with a user: t.me/<username> when they have one,
    otherwise the tg:// deep link by Telegram ID."""
    if username:
        return f"https://t.me/{username}"
    return f"tg://user?id={telegram_id}"


def _is_callback(target) -> bool:
    """True for CallbackQuery objects — duck-typed so mocked callbacks in
    tests (which carry a ``.message``) work the same way."""
    return isinstance(target, CallbackQuery) or getattr(target, "message", None) is not None


async def render_dashboard(target, session_factory, user, lang: str) -> None:
    """Show the main dashboard — edits the message for callbacks, sends new
    for plain messages."""
    async with session_factory() as session:
        summary = await wallet_svc.wallet_summary(session, user.id)
        from sqlalchemy import func, select  # noqa: PLC0415
        from app.models import Order  # noqa: PLC0415

        orders_result = await session.execute(
            select(func.count(Order.id)).where(Order.user_id == user.id)
        )
        orders = int(orders_result.scalar_one())

    text = (
        f"{t('dashboard_title', lang)}\n\n"
        + t(
            "dashboard_body", lang,
            balance=summary["available_str"],
            pending=summary["pending_str"],
            orders=orders,
        )
    )
    keyboard = dashboard_keyboard(lang)
    if _is_callback(target):
        try:
            await target.message.edit_text(text, reply_markup=keyboard)
        except TelegramBadRequest as exc:
            # Audit fix (4 Dec 2026): tapping a button whose text is
            # unchanged raises "message is not modified" — the old
            # catch-all re-sent the whole dashboard as a NEW message,
            # so the user got a duplicate. Swallow that case only.
            if "message is not modified" not in str(exc):
                await target.message.answer(text, reply_markup=keyboard)
        except Exception:
            await target.message.answer(text, reply_markup=keyboard)
        await target.answer()
    else:
        await target.answer(text, reply_markup=keyboard)


async def answer_or_edit(target, text: str, reply_markup=None) -> None:
    if _is_callback(target):
        try:
            await target.message.edit_text(text, reply_markup=reply_markup)
        except TelegramBadRequest as exc:
            # Audit fix (4 Dec 2026): "message is not modified" (a tap
            # whose text is unchanged) used to re-send the whole text
            # as a NEW message — a duplicate. Swallow that case only.
            if "message is not modified" not in str(exc):
                await target.message.answer(text, reply_markup=reply_markup)
        except Exception:
            await target.message.answer(text, reply_markup=reply_markup)
        await target.answer()
    else:
        await target.answer(text, reply_markup=reply_markup)
