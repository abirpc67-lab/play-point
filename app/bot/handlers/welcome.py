"""PLAY POINT — auto welcome for new members of the Main & Support group.

Owner order, 1 Dec 2026 (20:28): the welcome goes ONLY to the person
who joined, as a private DM — nobody else in the group sees it.
Only that group — never the Payment Proof group (proofs stay clean).
Bots (including our own bot) are never welcomed. A DM only reaches a
user who pressed /start on the bot at least once (Telegram blocks bot
DMs otherwise), so a joiner who never started the bot gets no welcome
— that is the price of keeping it private.
"""
from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.types import Message

from app.config import get_settings

logger = logging.getLogger(__name__)

router = Router()

# Main & Support group, when FORCE_JOIN_CHAT_IDS is not configured.
MAIN_GROUP_CHAT_ID = -5362892194

BOT_USERNAME = "playpointbd_official_bot"


def main_group_chat_id() -> int:
    """Main & Support group chat ID: the 2nd force-join group, else the
    known group ID."""
    settings = get_settings()
    if len(settings.force_join_chat_ids) >= 2:
        return settings.force_join_chat_ids[1]
    # Audit fix (4 Dec 2026): this hardcoded fallback used to be
    # silent — a config change could send welcomes for the wrong
    # group with no trace. Log loudly when it is used.
    logger.warning(
        "welcome: FORCE_JOIN_CHAT_IDS has fewer than 2 entries — "
        "falling back to hardcoded Main & Support group %s",
        MAIN_GROUP_CHAT_ID,
    )
    return MAIN_GROUP_CHAT_ID


def build_welcome_text(first_name: str, telegram_id: int) -> str:
    """Bilingual welcome (Bangla + English), with a tappable mention."""
    name = html.escape(first_name or "friend")
    mention = f'<a href="tg://user?id={telegram_id}">{name}</a>'
    return (
        f"👋 Welcome to PLAY POINT, {mention}! 🎉\n"
        "স্বাগতম! 🎮\n\n"
        "এখানে তুমি Google Play Points, Play Credit, Stars, Coupons কিনতে ও বিক্রি করতে পারবে — নিরাপদে, bot-এর মাধ্যমে।\n\n"
        f"🤖 শুরু করতে: @{BOT_USERNAME}-এ /start দাও\n"
        "💳 Payment: bKash / Nagad\n"
        "🛡️ সব deal bot দিয়ে করো — নিরাপদ থাকো।\n\n"
        "Welcome to PLAY POINT! Buy & sell Play Points safely via our bot. 🎮"
    )


@router.message(F.new_chat_members)
async def welcome_new_members(message: Message) -> None:
    if message.chat.id != main_group_chat_id():
        return
    for member in message.new_chat_members or []:
        if member.is_bot:
            continue
        # Private DM to the joiner ONLY — nobody else in the group
        # sees it. Fails silently when the user never pressed /start
        # (Telegram blocks bot DMs to users who never started the bot).
        try:
            await message.bot.send_message(
                member.id,
                build_welcome_text(member.first_name, member.id),
                parse_mode="HTML",
            )
        except Exception:
            continue
    # Milestone celebration (smart batch 3 #35): every 100th member.
    # This one stays in the group — it is a group celebration, not
    # a personal message.
    try:
        count = await message.bot.get_chat_member_count(message.chat.id)
    except Exception:
        return
    if count and count % 100 == 0:
        try:
            await message.answer(
                f"🎉🎉 {count} members! PLAY POINT family keeps growing — "
                "thank you all! 🎮\n"
                f"🎉🎉 {count} জন member! PLAY POINT পরিবার বড় হচ্ছে — ধন্যবাদ সবাইকে!",
            )
        except Exception:
            return
