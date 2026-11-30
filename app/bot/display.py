"""PLAY POINT — human-readable labels for stored codes.

Orders, transactions and activity rows store short codes (``pending``,
``play_credit``, ``sell_pending`` ...). Users must never see raw codes, so
every user-facing screen renders them through these helpers.
"""
from __future__ import annotations

_LABELS: dict[str, dict[str, tuple[str, str]]] = {
    "status": {
        "pending": ("Pending", "Pending"),
        "under_review": ("Under Review", "Under Review"),
        "approved": ("Approved", "অনুমোদিত"),
        "processing": ("Processing", "প্রক্রিয়াধীন"),
        "completed": ("Completed", "সম্পন্ন"),
        "rejected": ("Rejected", "বাতিল"),
        "cancellation_requested": ("Cancellation Requested", "বাতিলের আবেদন"),
        "cancelled": ("Cancelled", "বাতিল"),
        "active": ("Active", "সক্রিয়"),
        "suspended": ("Suspended", "স্থগিত"),
    },
    "kind": {
        "buy": ("Buy", "কেনা"),
        "sell": ("Sell", "বিক্রি"),
        "quick_sell": ("Quick Sell", "Quick Sell"),
    },
    "category": {
        "play_credit": ("Play Credit", "Play Credit"),
        "gpc": ("GPC", "GPC"),
        "coupon": ("Discount Coupon", "ডিসকাউন্ট কুপন"),
        "playpass_offer": ("PlayPass Offer", "PlayPass Offer"),
        "point_sell": ("Point Sell", "Point Sell"),
        "star": ("Star Sell", "স্টার সেল"),
    },
    "txn_kind": {
        "deposit": ("Deposit", "ডিপোজিট"),
        "withdrawal": ("Withdrawal", "উত্তোলন"),
        "buy": ("Buy", "কেনা"),
        "sell": ("Sell", "বিক্রি"),
        "quick_sell": ("Quick Sell", "Quick Sell"),
        "sell_pending": ("Sell — payout pending", "বিক্রি — পেমেন্ট pending"),
        "sell_release": ("Sell — payout released", "বিক্রি — পেমেন্ট রিলিজ"),
        "sell_credit": ("Sell payout", "বিক্রির পেমেন্ট"),
        "adjustment": ("Adjustment", "সমন্বয়"),
        "refund": ("Refund", "রিফান্ড"),
    },
    "activity": {
        "user.suspend": ("Account suspended", "অ্যাকাউন্ট স্থগিত"),
        "user.reactivate": ("Account reactivated", "অ্যাকাউন্ট চালু"),
    },
}


def _label(group: str, value: str | None, lang: str) -> str:
    if not value:
        return "—"
    entry = _LABELS.get(group, {}).get(value)
    if entry is not None:
        return entry[1] if lang == "bn" else entry[0]
    # Unknown code — prettify it instead of showing snake_case.
    return value.replace(".", " ").replace("_", " ").title()


def status_label(value: str | None, lang: str) -> str:
    return _label("status", value, lang)


def kind_label(value: str | None, lang: str) -> str:
    return _label("kind", value, lang)


def category_label(value: str | None, lang: str) -> str:
    return _label("category", value, lang)


def txn_kind_label(value: str | None, lang: str) -> str:
    return _label("txn_kind", value, lang)


def activity_label(value: str | None, lang: str) -> str:
    return _label("activity", value, lang)
