"""PLAY POINT — auto-post payment proofs to the Payment Proof group.

Owner order (voice note 30 Nov 23:17, confirmed in chat 1 Dec 08:25):
when an order or a deposit is approved, the bot automatically posts the
payment proof to the Payment Proof Telegram group. Withdrawals are
posted too (user order 1 Dec 12:41).

Style (user order 1 Dec 13:54, with his Satu Digital screenshot):
the Satu Digital "New Purchase" format — header, separator, masked
buyer, product, quantity, total, ref ID, separator, full date/time.
Fields that are missing are OMITTED, never shown as "—" (the old
style's "Method: — / Account: — / TrxID: —" lines are gone). A proof
screenshot, when one exists, is sent as the photo with the text as
caption; otherwise text-only.

Best-effort by design: a failed group post must never break the approval
itself — errors are logged and swallowed, and the function reports
success/failure to the caller. Sends retry once (the 1 Dec 12:25
deposit approval produced no post and Render's logs for that window
are gone, so a transient failure could never be diagnosed).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram.types import FSInputFile

from app.config import get_settings
from app.services.proofs import is_proof_filename, proof_dir
from app.utils import money_str

logger = logging.getLogger("play_point.group_posts")

DHAKA = ZoneInfo("Asia/Dhaka")


def payment_proof_group_id() -> int:
    """Telegram chat ID of the Payment Proof group (PAYMENT_PROOF_CHAT_ID)."""
    return get_settings().payment_proof_chat_id


# Main & Support group, when FORCE_JOIN_CHAT_IDS is not configured.
MAIN_GROUP_CHAT_ID = -5362892194


def main_group_chat_id() -> int:
    """Main & Support group chat ID: the 2nd force-join group, else the
    known group ID. (Twin of app.bot.handlers.welcome.main_group_chat_id
    — same value, kept here so the service layer does not import a
    handler module.)"""
    settings = get_settings()
    if len(settings.force_join_chat_ids) >= 2:
        return settings.force_join_chat_ids[1]
    return MAIN_GROUP_CHAT_ID

SEP = "────────────────"


def _as_dhaka(when: datetime | None) -> datetime:
    """Naive datetimes are UTC (SQLite stores naive UTC) — normalise
    to aware UTC first. Audit fix (4 Dec 2026): astimezone() on a
    naive value silently treats it as server-local time, which is
    wrong by the server's UTC offset."""
    if when is None:
        return datetime.now(DHAKA)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(DHAKA)


def dhaka_now_str(when: datetime | None = None) -> str:
    """'01 Dec 2026, 02:15 PM' in Asia/Dhaka (short form, kept for logs)."""
    return _as_dhaka(when).strftime("%d %b %Y, %I:%M %p")


def dhaka_long_str(when: datetime | None = None) -> str:
    """'Tuesday, 01 December 2026 at 02:15:00 PM' in Asia/Dhaka —
    the Satu Digital purchase-post date format."""
    return _as_dhaka(when).strftime("%A, %d %B %Y at %I:%M:%S %p")


def mask_buyer(name: str | None, telegram_id: int | None) -> str:
    """'R••• (771••••••)' — Satu Digital style: first letter of the
    name + dots, Telegram ID first 3 digits + dots. Never leaks the
    full name or ID in the public proof group."""
    initial = (name or "").strip()[:1]
    tid = str(telegram_id) if telegram_id else ""
    masked_id = (tid[:3] + "••••••") if len(tid) > 3 else (tid + "••••••" if tid else "••••••")
    if initial:
        return f"{initial}••• ({masked_id})"
    return f"••• ({masked_id})"


def mask_payout_account(number: str | None) -> str:
    """'013••••••510' — first 3 + dots + last 3 (withdrawal payout)."""
    s = str(number or "").strip()
    if not s:
        return "—"
    if len(s) <= 6:
        return s + "••••••"
    return s[:3] + "••••••" + s[-3:]


def _qty_str(quantity) -> str:
    """'1' for Decimal('1.0000') / '1.0000' / 1, '1.5' for '1.5000'."""
    if quantity is None:
        return ""
    try:
        return format(Decimal(str(quantity)), "f").rstrip("0").rstrip(".") or "0"
    except Exception:  # noqa: BLE001 — fall back to plain str
        return str(quantity)


def build_payment_success_text(
    kind: str,
    ref: str,
    amount: Decimal,
    method_name: str | None = None,
    account_number: str | None = None,
    reference: str | None = None,
    when: datetime | None = None,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
    product_name: str | None = None,
    quantity=None,
) -> str:
    """Caption for the group post, Satu Digital "New Purchase" style.

    ``kind`` is 'order', 'deposit' or 'withdrawal'. Missing fields are
    omitted entirely — no "—" placeholder lines. Orders show product +
    quantity; deposits show method + TrxID; withdrawals show method +
    masked payout account and no TrxID.
    """
    if kind == "order":
        header, who = "🎉 New Purchase", "Buyer"
    elif kind == "deposit":
        header, who = "💰 New Deposit", "User"
    else:
        header, who = "✅ Withdrawal Approved", "User"
    lines = [header, SEP, f"👤 {who} : {mask_buyer(buyer_name, buyer_telegram_id)}"]
    if kind == "order" and product_name:
        lines.append(f"🛍️ Product : {product_name}")
    if kind == "order" and quantity is not None:
        lines.append(f"📊 Qty : {_qty_str(quantity)}")
    if kind in ("deposit", "withdrawal") and method_name:
        lines.append(f"💳 Method : {method_name}")
    if kind == "withdrawal" and account_number:
        lines.append(f"📱 Account : {mask_payout_account(account_number)}")
    lines.append(f"💰 {'Total' if kind == 'order' else 'Amount'} : {money_str(amount)} BDT")
    if kind != "withdrawal" and reference:
        lines.append(f"🔢 TrxID : {reference}")
    lines.append(f"🆔 Ref ID : {ref}")
    lines += [SEP, f"📅 {dhaka_long_str(when)}"]
    return "\n".join(lines)


def build_free_account_text(
    *,
    ref: str,
    country_name: str,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
    when: datetime | None = None,
    perks_fee_bdt: Decimal | None = None,
) -> str:
    """Announcement for an approved free Play Points account, same Satu
    Digital layout as the payment posts (owner order 1 Dec 14:05: post
    to the Main group like the earlier posts, and to the Payment Proof
    group too). No price — it was free.

    Perks (owner order 4 Dec 2026): when the user paid the one-time
    Perks fee, the Total shows it (never 'FREE' for a paid add-on)
    and a Perks line is added."""
    lines = [
        "🎁 Free Play Points Account",
        SEP,
        f"👤 User : {mask_buyer(buyer_name, buyer_telegram_id)}",
        f"🛍️ Product : {country_name} Play Points Account",
    ]
    if perks_fee_bdt is not None:
        lines.append("🎁 Perks : ON")
        lines.append(f"💰 Total : {money_str(perks_fee_bdt)} BDT")
    else:
        lines.append("💰 Total : FREE")
    lines += [
        f"🆔 Ref ID : {ref}",
        SEP,
        f"📅 {dhaka_long_str(when)}",
    ]
    return "\n".join(lines)


def build_free_item_claim_text(
    *,
    ref: str,
    item_name: str,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
    when: datetime | None = None,
) -> str:
    """Announcement for a claimed free item (Avira, owner order
    4 Dec 2026), same Satu Digital layout as the payment posts.
    No price — it was free."""
    lines = [
        "🎁 Free Item Claimed",
        SEP,
        f"👤 User : {mask_buyer(buyer_name, buyer_telegram_id)}",
        f"🛍️ Item : {item_name}",
        "💰 Total : FREE",
        f"🆔 Ref ID : {ref}",
        SEP,
        f"📅 {dhaka_long_str(when)}",
    ]
    return "\n".join(lines)


async def post_free_item_claimed(
    bot,
    *,
    claim_id: int,
    item_name: str,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
) -> bool:
    """Post a free-item claim to the Payment Proof group ONLY
    (owner order 4 Dec 2026 — never the Main group). Same
    best-effort rule as the other group posts: retry once after 2s,
    log every attempt, never raise — a failed post must never break
    the claim or the user's confirmation."""
    if bot is None:
        logger.warning("group free-item claim post skipped (claim=%s): no bot", claim_id)
        return False
    text = build_free_item_claim_text(
        ref=f"AVIRA-{claim_id}", item_name=item_name,
        buyer_name=buyer_name, buyer_telegram_id=buyer_telegram_id,
    )
    try:
        chat_id = payment_proof_group_id()
        for attempt in (1, 2):
            try:
                await bot.send_message(chat_id, text)
                logger.info(
                    "group free-item claim post sent (claim=%s chat=%s attempt=%s)",
                    claim_id, chat_id, attempt)
                return True
            except Exception:  # noqa: BLE001 — retry once, then give up
                logger.warning(
                    "group free-item claim post failed (claim=%s chat=%s attempt=%s)",
                    claim_id, chat_id, attempt, exc_info=True)
                if attempt == 1:
                    await asyncio.sleep(2)
        return False
    except Exception:  # noqa: BLE001 — group post must never break claims
        logger.warning("group free-item claim post failed (claim=%s)", claim_id, exc_info=True)
        return False


async def post_free_account_approved(
    bot,
    *,
    req_id: int,
    country_name: str,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
    perks_fee_bdt: Decimal | None = None,
) -> bool:
    """Post the free-account approval to BOTH groups — Main & Support
    and Payment Proof — same text, retry once per group. Never raises;
    returns True only when both groups got the post."""
    if bot is None:
        logger.warning("group free-account post skipped (req=%s): no bot", req_id)
        return False
    text = build_free_account_text(
        ref=f"FA-{req_id}", country_name=country_name,
        buyer_name=buyer_name, buyer_telegram_id=buyer_telegram_id,
        perks_fee_bdt=perks_fee_bdt,
    )
    ok = True
    for chat_id in (main_group_chat_id(), payment_proof_group_id()):
        sent = False
        for attempt in (1, 2):
            try:
                await bot.send_message(chat_id, text)
                logger.info(
                    "group free-account post sent (req=%s chat=%s attempt=%s)",
                    req_id, chat_id, attempt)
                sent = True
                break
            except Exception:  # noqa: BLE001 — retry once, then give up
                logger.warning(
                    "group free-account post failed (req=%s chat=%s attempt=%s)",
                    req_id, chat_id, attempt, exc_info=True)
                if attempt == 1:
                    await asyncio.sleep(2)
        ok = ok and sent
    return ok


def _resolve_proof_file(proof_path: str | None) -> Path | None:
    """Return the on-disk proof photo, or None when there is none.

    ``proof_path`` is stored as a bare filename (``order_12.jpg``) — it
    lives under the proofs dir. An absolute path is used as-is (tests).
    """
    if not proof_path:
        return None
    candidate = Path(proof_path)
    if not candidate.is_absolute():
        if not is_proof_filename(proof_path):
            return None
        candidate = proof_dir() / proof_path
    return candidate if candidate.is_file() else None


async def post_payment_success(
    bot,
    *,
    kind: str,
    ref: str,
    amount: Decimal,
    method_name: str | None = None,
    account_number: str | None = None,
    reference: str | None = None,
    proof_path: str | None = None,
    when: datetime | None = None,
    buyer_name: str | None = None,
    buyer_telegram_id: int | None = None,
    product_name: str | None = None,
    quantity=None,
) -> bool:
    """Post the payment proof to the Payment Proof group.

    Sends the screenshot with the text as caption when a proof photo
    exists, otherwise a text-only message. Never raises — returns False
    when there is no bot, no group, or the send fails.

    Retries once after a short pause: the 1 Dec 12:25 deposit approval
    produced no group post and Render's logs for that 4-hour window are
    gone, so a transient Telegram failure could never be diagnosed —
    a retry makes one-off failures far less likely, and every attempt
    is now logged (success included) so the next miss leaves a trace.
    """
    if bot is None:
        logger.warning("group payment post skipped (kind=%s ref=%s): no bot", kind, ref)
        return False
    try:
        chat_id = payment_proof_group_id()
        text = build_payment_success_text(
            kind, ref, amount, method_name, account_number, reference, when,
            buyer_name, buyer_telegram_id, product_name, quantity,
        )
        photo = _resolve_proof_file(proof_path)
        for attempt in (1, 2):
            try:
                if photo is not None:
                    await bot.send_photo(chat_id, FSInputFile(str(photo)), caption=text)
                else:
                    await bot.send_message(chat_id, text)
                logger.info(
                    "group payment post sent (kind=%s ref=%s chat=%s attempt=%s)",
                    kind, ref, chat_id, attempt)
                return True
            except Exception:  # noqa: BLE001 — retry once, then give up
                logger.warning(
                    "group payment post failed (kind=%s ref=%s chat=%s attempt=%s)",
                    kind, ref, chat_id, attempt, exc_info=True)
                if attempt == 1:
                    await asyncio.sleep(2)
        return False
    except Exception:  # noqa: BLE001 — group post must never break approvals
        logger.warning("group payment post failed (kind=%s ref=%s)", kind, ref, exc_info=True)
        return False
