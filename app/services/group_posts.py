"""PLAY POINT — auto-post "Payment Successful" to the Payment Proof group.

Owner order (voice note 30 Nov 23:17, confirmed in chat 1 Dec 08:25):
when an order or a deposit is approved, the bot automatically posts the
payment proof to the Payment Proof Telegram group — amount, payment
method, account number, TrxID and time, plus the payment screenshot
when one exists. Withdrawals are posted too (user order 1 Dec 12:41):
amount, method, the customer's account number and time — no TrxID
and no photo, because a withdrawal has neither.

Best-effort by design: a failed group post must never break the approval
itself — errors are logged and swallowed, and the function reports
success/failure to the caller.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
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


def dhaka_now_str(when: datetime | None = None) -> str:
    """'01 Dec 2026, 02:15 PM' in Asia/Dhaka."""
    moment = when.astimezone(DHAKA) if when is not None else datetime.now(DHAKA)
    return moment.strftime("%d %b %Y, %I:%M %p")


def build_payment_success_text(
    kind: str,
    ref: str,
    amount: Decimal,
    method_name: str | None = None,
    account_number: str | None = None,
    reference: str | None = None,
    when: datetime | None = None,
) -> str:
    """Caption for the group post. ``kind`` is 'order', 'deposit' or
    'withdrawal' — withdrawals have no TrxID, so that line is omitted."""
    if kind == "withdrawal":
        header = "✅ Withdrawal Approved"
        title = f"🧾 Withdrawal {ref}"
    else:
        header = "✅ Payment Successful"
        title = f"🧾 Order {ref}" if kind == "order" else f"🧾 Deposit {ref}"
    lines = [
        header,
        title,
        f"💰 Amount: {money_str(amount)} BDT",
        f"💳 Method: {method_name or '—'}",
        f"📱 Account: {account_number or '—'}",
    ]
    if kind != "withdrawal":
        lines.append(f"🔢 TrxID: {reference or '—'}")
    lines.append(f"🕐 Time: {dhaka_now_str(when)}")
    return "\n".join(lines)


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
            kind, ref, amount, method_name, account_number, reference, when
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
