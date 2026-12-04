"""PLAY POINT — force-join gate.

Flow (owner order, 30 Nov 2026): on /start the user sees the group list
with links, taps a link, joins the group, comes back and taps Verify.
The bot checks membership in each group via getChatMember and only then
opens the dashboard. Admins bypass the check. Groups are listed in
GROUP_LINKS; their chat IDs come from FORCE_JOIN_CHAT_IDS (same order).
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from app.bot.handlers.common import answer_or_edit, render_dashboard
from app.bot.keyboards import join_keyboard, language_keyboard
from app.config import get_settings
from app.i18n import t
from app.services import users as users_svc

router = Router()

# (button label, invite link) — same order as FORCE_JOIN_CHAT_IDS.
GROUP_LINKS: list[tuple[str, str]] = [
    ("✅ Payment Proof", "https://t.me/+QcDsvtIQMXxjYWI1"),
    ("🆘 Main & Support Group", "https://t.me/+5ImL-ulVZQFlZGFl"),
]

# Display names used when telling the user which group is still missing.
GROUP_NAMES: list[str] = ["Payment Proof", "Main & Support Group"]

JOINED_STATUSES = {"member", "administrator", "creator", "restricted"}


def force_join_enabled() -> bool:
    settings = get_settings()
    return bool(settings.force_join_chat_ids) and len(
        settings.force_join_chat_ids
    ) == len(GROUP_LINKS)


def is_admin(telegram_id: int) -> bool:
    return telegram_id in get_settings().admin_ids


async def needs_join_verification(db_user) -> bool:
    """True when the user must still pass the force-join check."""
    if is_admin(db_user.telegram_id):
        return False
    if not force_join_enabled():
        return False
    return not db_user.join_verified


async def show_join_screen(target, lang: str) -> None:
    await answer_or_edit(
        target, t("join_required", lang), join_keyboard(lang, GROUP_LINKS)
    )


async def missing_groups(bot, telegram_id: int) -> list[str] | None:
    """Group names the user is NOT a member of right now (empty list =
    member of all force-join groups; None = the check itself failed).
    Used by Verify AND by the leave-guard middleware: a user who
    leaves any group loses bot access until they re-join."""
    settings = get_settings()
    chat_ids = settings.force_join_chat_ids
    if not chat_ids or len(chat_ids) != len(GROUP_LINKS):
        return []
    missing: list[str] = []
    try:
        for chat_id, name in zip(chat_ids, GROUP_NAMES):
            member = await bot.get_chat_member(chat_id, telegram_id)
            if member.status not in JOINED_STATUSES:
                missing.append(name)
    except Exception:
        return None
    return missing


@router.callback_query(F.data == "join:verify")
async def cb_verify_join(
    callback: CallbackQuery, db_user, lang: str, session_factory,
    state: FSMContext | None = None,
):
    settings = get_settings()
    chat_ids = settings.force_join_chat_ids
    if not chat_ids or len(chat_ids) != len(GROUP_LINKS):
        await callback.answer(t("join_check_failed", lang), show_alert=True)
        return
    missing = await missing_groups(callback.bot, db_user.telegram_id)
    if missing is None:
        await callback.answer(t("join_check_failed", lang), show_alert=True)
        return
    if missing:
        text = t("join_not_joined", lang, groups=" + ".join(missing))
        await answer_or_edit(
            callback, text + "\n\n" + t("join_required", lang),
            join_keyboard(lang, GROUP_LINKS),
        )
        await callback.answer()
        return
    language_set = True
    async with session_factory() as session:
        user = await users_svc.get_user_by_telegram(session, db_user.telegram_id)
        if user is not None:
            user.join_verified = True
            language_set = bool(user.language_set)
            await session.commit()
            # Audit fix (4 Dec 2026): a /start ref_<id> payload stashed
            # before the join screen is applied now that the user is
            # verified — otherwise the referral was silently lost.
            if state is not None:
                data = await state.get_data()
                pending = data.get("pending_referrer_id")
                if pending:
                    await users_svc.apply_referral(session, db_user.telegram_id, pending)
                    await state.update_data(pending_referrer_id=None)
    await callback.answer(t("join_verified", lang))
    if not language_set:
        # First time through: the user has never picked a language — show
        # the Bangla / English picker BEFORE the dashboard. Picking one
        # (cb_language) saves it and opens the dashboard in that language.
        # Users who already picked one go straight to the dashboard, and
        # can still change it later via menu Language Settings.
        await answer_or_edit(callback, t("welcome", lang), language_keyboard())
        return
    await render_dashboard(callback, session_factory, db_user, lang)
