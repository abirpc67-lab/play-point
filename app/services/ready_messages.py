"""PLAY POINT — ready-made messages for the admin dashboard.

Owner order 1 Dec 2026: keep MANY ready messages on the dashboard —
the admin knows how logins go, so the texts cover every login step
(ask for code, wrong password, new password, waiting, done...). The
admin picks one on the dashboard and sends it to a user in one tap,
or copies it. Seeded on startup; re-seeding never overwrites a message
the admin edited (matched by ``key``).
"""
from __future__ import annotations

from sqlalchemy import select

from app.models import ReadyMessage

# (key, category, title, text_en, text_bn) — sort_order follows the list.
SEED_MESSAGES: list[tuple[str, str, str, str, str]] = [
    (
        "fa_ask_code",
        "🎁 Free Items",
        "Ask for login code",
        "🔑 I need a code to log in to your Google account.\n\n"
        "Please send the verification code here — tap the button below, then type the code.",
        "🔑 তোমার Google account-এ login করতে একটা code লাগবে।\n\n"
        "Verification code-টা এখানে পাঠাও — নিচের button-টা চেপে code-টা লিখে পাঠাও।",
    ),
    (
        "fa_password_wrong",
        "🎁 Free Items",
        "Password incorrect — reset & send new",
        "❌ Your password is incorrect — I could not log in.\n\n"
        "Please reset your password with 'Forgot password', then send the NEW password here — "
        "tap the button below, then type the new password.\n\n"
        "One wrong password is no problem, just send the new one.",
        "❌ তোমার password ভুল — login করা যায়নি।\n\n"
        "দয়া করে 'Forgot password' দিয়ে password reset করো, তারপর NEW password-টা এখানে পাঠাও — "
        "নিচের button-টা চেপে নতুন password-টা লিখে পাঠাও।\n\n"
        "একবার ভুল হলে কোনো সমস্যা নাই, শুধু নতুনটা পাঠাও।",
    ),
    (
        "fa_new_password_received",
        "🎁 Free Items",
        "New password received — trying again",
        "✅ Got your new password. I will try logging in again now — please wait a little.",
        "✅ নতুন password পেয়েছি। এখন আবার login করে দেখছি — একটু অপেক্ষা করো।",
    ),
    (
        "fa_approve_phone",
        "🎁 Free Items",
        "Tap Yes / Approve on your phone",
        "📱 Google is asking for approval on your phone.\n\n"
        "Please open the Google notification on your phone and tap 'Yes' / 'Approve'.",
        "📱 Google তোমার ফোনে approval চাইছে।\n\n"
        "ফোনে Google-এর notification খুলে 'Yes' / 'Approve' চাপো।",
    ),
    (
        "fa_working",
        "🎁 Free Items",
        "Working on your account — please wait",
        "⏳ I am working on your account now — turning on Play Points. Please wait a little, I will message you when it is ready.",
        "⏳ তোমার account-এর কাজ করছি — Play Points on করছি। একটু অপেক্ষা করো, ready হলে message দিবো।",
    ),
    (
        "fa_ready",
        "🎁 Free Items",
        "Your free account is ready",
        "🎉 Your free Play Points account is ready! Play Points is now on for your account. Enjoy! 🎮",
        "🎉 তোমার free Play Points account ready! তোমার account-এ Play Points on হয়ে গেছে। Enjoy করো! 🎮",
    ),
    (
        "general_join_groups",
        "💬 General",
        "Join our groups first",
        "👋 To use the bot, please join both our groups first:\n\n"
        "✅ Payment Proof\n🆘 Main & Support Group\n\n"
        "Then tap Verify in the bot.",
        "👋 Bot ব্যবহার করতে প্রথমে আমাদের দুইটা group-এই Join করো:\n\n"
        "✅ Payment Proof\n🆘 Main & Support Group\n\n"
        "তারপর bot-এ Verify চাপো।",
    ),
    (
        "general_payment_received",
        "💬 General",
        "Payment received",
        "✅ Payment received. Thank you! Your order is being processed.",
        "✅ Payment পেয়েছি। ধন্যবাদ! তোমার order process হচ্ছে।",
    ),
    (
        "general_order_approved",
        "💬 General",
        "Order approved",
        "✅ Your order was approved! Please check the Payment Proof group for the confirmation post.",
        "✅ তোমার order approve হয়েছে! Confirmation post-টা Payment Proof group-এ দেখো।",
    ),
    (
        "general_contact_support",
        "💬 General",
        "Contact support",
        "🆘 For help, message the admin or ask in the Main & Support Group — we reply as fast as we can.",
        "🆘 সাহায্যের জন্য admin-কে message করো বা Main & Support Group-এ বলো — যত তাড়াতাড়ি পারি reply দিবো।",
    ),
]


async def ensure_seed(session) -> int:
    """Insert any missing seed messages (by key). Returns how many were
    added — 0 on every later startup. Never touches existing rows."""
    existing = set(
        (await session.execute(select(ReadyMessage.key))).scalars().all()
    )
    added = 0
    for order, (key, category, title, text_en, text_bn) in enumerate(SEED_MESSAGES):
        if key in existing:
            continue
        session.add(ReadyMessage(
            key=key, category=category, title=title,
            text_en=text_en, text_bn=text_bn,
            sort_order=order, is_active=True,
        ))
        added += 1
    if added:
        await session.commit()
    return added


async def list_active(session) -> list[ReadyMessage]:
    stmt = (
        select(ReadyMessage)
        .where(ReadyMessage.is_active.is_(True))
        .order_by(ReadyMessage.category, ReadyMessage.sort_order, ReadyMessage.id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def list_all(session) -> list[ReadyMessage]:
    stmt = select(ReadyMessage).order_by(
        ReadyMessage.category, ReadyMessage.sort_order, ReadyMessage.id
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_message(session, msg_id: int) -> ReadyMessage | None:
    return await session.get(ReadyMessage, msg_id)


async def create_message(session, key: str, category: str, title: str,
                         text_en: str, text_bn: str) -> ReadyMessage:
    from sqlalchemy.exc import IntegrityError  # noqa: PLC0415
    key = (key or "").strip().lower().replace(" ", "_")
    if not key:
        raise ValueError("key is required")
    if not title.strip() or not text_en.strip():
        raise ValueError("title and English text are required")
    row = ReadyMessage(
        key=key, category=(category or "General").strip() or "General",
        title=title.strip(), text_en=text_en.strip(),
        text_bn=(text_bn or "").strip() or text_en.strip(),
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ValueError(f"a ready message with key '{key}' already exists")
    return row


async def update_message(session, msg_id: int, **fields) -> ReadyMessage | None:
    row = await get_message(session, msg_id)
    if row is None:
        return None
    for name in ("category", "title", "text_en", "text_bn", "sort_order"):
        if name in fields and fields[name] is not None:
            setattr(row, name, fields[name])
    await session.commit()
    return row


async def set_active(session, msg_id: int, active: bool) -> ReadyMessage | None:
    row = await get_message(session, msg_id)
    if row is None:
        return None
    row.is_active = active
    await session.commit()
    return row


async def delete_message(session, msg_id: int) -> bool:
    row = await get_message(session, msg_id)
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True


def text_for(user_language: str | None, row: ReadyMessage) -> str:
    """The message in the user's language (bn or en)."""
    return row.text_bn if (user_language or "en") == "bn" else row.text_en
