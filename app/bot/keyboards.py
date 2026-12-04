"""PLAY POINT — Telegram inline keyboards (aiogram 3).

Callback data is kept short (Telegram's 64-byte limit).
"""
from __future__ import annotations

from urllib.parse import quote

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.display import status_label
from app.i18n import t
from app.utils import money_str


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇧🇩 বাংলা", callback_data="lang:bn"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="lang:en"),
        ]
    ])


def dashboard_keyboard(lang: str) -> InlineKeyboardMarkup:
    # Full 14-item menu — owner order 30 Nov 15:18: Quick Sell replaced by
    # PlayPass Offer Sell (Quick Sell flow code stays, unreachable from menu).
    buttons = [
        ("menu_buy", "menu:buy"),
        ("menu_sell", "menu:sell"),
        ("menu_playpass_sell", "menu:playpass_sell"),
        ("menu_coupon_sell", "menu:coupon_sell"),
        ("menu_star_sell", "menu:star_sell"),
        ("menu_free_items", "menu:free_items"),
        ("menu_wallet", "menu:wallet"),
        ("menu_my_orders", "menu:orders"),
        ("menu_my_activity", "menu:activity"),
        ("menu_tx_history", "menu:txhistory"),
        ("menu_receipt", "menu:receipts"),
        ("menu_cancel_order", "menu:cancel"),
        ("menu_announcements", "menu:announcements"),
        ("menu_help", "menu:help"),
        ("menu_language", "menu:language"),
        ("menu_profile", "menu:profile"),
    ]
    rows = []
    for i in range(0, len(buttons), 2):
        row = [
            InlineKeyboardButton(text=t(key, lang), callback_data=data)
            for key, data in buttons[i:i + 2]
        ]
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_home_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ]
    ])


def home_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")]
    ])


def free_items_keyboard(lang: str) -> InlineKeyboardMarkup:
    """Free Items list — one button per free item, then Back/Home.
    Link flow (owner order 30 Nov 19:12): no stock concept, so no dot."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("free_item_avira", lang),
            callback_data="free:avira",
        )],
        [InlineKeyboardButton(
            text=t("free_item_playpoints", lang),
            callback_data="free:playpoints",
        )],
        [
            InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ],
    ])


def free_perks_keyboard(lang: str, fee: str) -> InlineKeyboardMarkup:
    """Play Points Perks choice (owner order 4 Dec 2026): pay the
    one-time fee to turn Perks ON, or continue completely free.
    Cancel drops the whole free-account flow — no request is created."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("free_pp_perks_on_button", lang, fee=fee),
            callback_data="free:pp:perks:on",
        )],
        [InlineKeyboardButton(
            text=t("free_pp_perks_off_button", lang),
            callback_data="free:pp:perks:off",
        )],
        [InlineKeyboardButton(text=t("cancel", lang), callback_data="free:pp:cancel")],
    ])


def free_perks_method_keyboard(lang: str, methods: list) -> InlineKeyboardMarkup:
    """Payment method picker for the Perks fee. Back returns to the
    Perks choice (the email + password are kept in FSM state)."""
    rows = [
        [InlineKeyboardButton(
            text=f"💳 {m.name}",
            callback_data=f"free:pp:perks:m:{m.id}")]
        for m in methods
    ]
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="free:pp:perks:back"),
        InlineKeyboardButton(text=t("cancel", lang), callback_data="free:pp:cancel"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def free_perks_payment_keyboard(lang: str) -> InlineKeyboardMarkup:
    """TrxID / screenshot steps of the Perks payment. Back returns to
    the Perks choice; Cancel drops the whole free-account flow."""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t("back", lang), callback_data="free:pp:perks:back"),
        InlineKeyboardButton(text=t("cancel", lang), callback_data="free:pp:cancel"),
    ]])


def order_created_keyboard(lang: str, order_number: str | None = None, amount: str | None = None, amount_label: str = "Payout") -> InlineKeyboardMarkup:
    """Order-created reply: a DM Admin button (message the admin about this
    order) above Home. The button opens the admin chat with a pre-filled
    message carrying the order ID, amount and status, so the user connects
    with all the details ready — they just tap send (Telegram never
    auto-sends a pre-filled message). Admin link is the owner's Telegram,
    same as the Custom Amount flow's Contact Admin button."""
    if order_number and amount is not None:
        prefill = (
            "Hi! I need help with my order.\n"
            f"🆔 Order ID: {order_number}\n"
            f"💰 {amount_label}: {amount} BDT\n"
            "📌 Status: Pending"
        )
        url = "https://t.me/abirhasan6738?text=" + quote(prefill)
    else:
        url = "https://t.me/abirhasan6738"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("contact_admin", lang), url=url)],
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")],
    ])


def confirm_cancel_keyboard(lang: str, confirm_data: str, help_step: str | None = None) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text=t("confirm", lang), callback_data=confirm_data),
            InlineKeyboardButton(text=t("cancel", lang), callback_data="nav:home"),
        ]
    ]
    if help_step:
        rows.append([InlineKeyboardButton(
            text=t("buy_need_help", lang), callback_data=f"buy:help:{help_step}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------- guided buy
# (owner order 2 Dec 2026): new users get a first-time guide, quantity
# buttons, and a 🆘 help button on every buy step that also lets them
# talk to the admin. The admin link is the owner's Telegram, same as
# the order-created Contact Admin button.
ADMIN_CONTACT_URL = "https://t.me/abirhasan6738"


def _buy_help_row(lang: str, step: str) -> list:
    return [InlineKeyboardButton(
        text=t("buy_need_help", lang), callback_data=f"buy:help:{step}")]


def buy_guide_keyboard(lang: str) -> InlineKeyboardMarkup:
    """First-time buy guide: Got it → category list; Contact Admin →
    the owner's Telegram; Home."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t("buy_guide_got_it", lang), callback_data="buy:guide:ok")],
        [InlineKeyboardButton(text=t("contact_admin", lang), url=ADMIN_CONTACT_URL)],
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")],
    ])


def buy_step_keyboard(lang: str, step: str) -> InlineKeyboardMarkup:
    """Help + Back/Home row for message-answered buy steps (quantity,
    TrxID, screenshot, email)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        _buy_help_row(lang, step),
        [
            InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ],
    ])


def buy_quantity_keyboard(lang: str, quantities: list) -> InlineKeyboardMarkup:
    """Tap-to-pick quantity buttons (only quantities within the
    product's min/max) + help + Back/Home."""
    rows = []
    for i in range(0, len(quantities), 5):
        rows.append([
            InlineKeyboardButton(text=str(q), callback_data=f"buy:qty:{q}")
            for q in quantities[i:i + 5]
        ])
    rows.append(_buy_help_row(lang, "quantity"))
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def buy_help_keyboard(lang: str, step: str) -> InlineKeyboardMarkup:
    """Shown with a step's help text: Contact Admin opens the owner's
    Telegram with a pre-filled message naming the stuck step, so the
    user just taps send — same pattern as order_created_keyboard."""
    prefill = (
        "Hi! I need help buying.\n"
        f"I'm stuck at step: {step}.\n"
        "Please help me."
    )
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=t("contact_admin", lang),
            url=ADMIN_CONTACT_URL + "?text=" + quote(prefill))],
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")],
    ])


def package_keyboard(lang: str, products: list, help_step: str | None = None,
                     prices: dict | None = None) -> InlineKeyboardMarkup:
    """Buy package buttons. The price is shown on each button (owner order
    2 Dec 2026 — the step text promises 'দাম button-এই লেখা আছে'), from
    the product's real buy_price, never invented. ``prices`` maps
    product id -> buy price; without it the button shows the name only."""
    rows = [
        [InlineKeyboardButton(
            text=(f"📦 {p.name} — {money_str(prices[p.id])} BDT"
                  if prices and p.id in prices else f"📦 {p.name}"),
            callback_data=f"buy:pkg:{p.id}",
        )]
        for p in products
    ]
    if help_step:
        rows.append(_buy_help_row(lang, help_step))
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def join_keyboard(lang: str, groups: list) -> InlineKeyboardMarkup:
    """Force-join screen — URL buttons to each group + a Verify button."""
    rows = [
        [InlineKeyboardButton(text=name, url=url)]
        for name, url in groups
    ]
    rows.append([
        InlineKeyboardButton(text=t("join_verify", lang), callback_data="join:verify"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def buy_category_keyboard(lang: str, categories: list) -> InlineKeyboardMarkup:
    """Buy submenu — owner order (30 Nov): Play Points Accounts + Card Buy.
    Guided buy: a 🆘 help row on this first step too."""
    rows = [
        [InlineKeyboardButton(
            text=c.name,
            callback_data=f"buy:cat:{c.id}",
        )]
        for c in categories
    ]
    rows.append(_buy_help_row(lang, "package"))
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sell_category_keyboard(lang: str) -> InlineKeyboardMarkup:
    # Play Credit + Point Sell + Star Sell — owner order 30 Nov 15:46
    # (Star Sell added 30 Nov 19:46, per-star rate 1.1 BDT).
    # GPC is the same thing as Play Credit, removed by owner order.
    # Audit fix (4 Dec 2026): labels go through i18n (they were
    # hard-coded English while the rest of the menu is translated).
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t("sell_cat_play_credit", lang), callback_data="sell:cat:play_credit"),
        ],
        [
            InlineKeyboardButton(text=t("sell_cat_point_sell", lang), callback_data="sell:cat:point_sell"),
        ],
        [
            InlineKeyboardButton(text=t("sell_cat_star", lang), callback_data="sell:cat:star"),
        ],
        [
            InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ],
    ])


def sell_country_keyboard(
    lang: str, products: list, kind: str = "sell",
    prices: dict | None = None, per_unit: bool = False,
) -> InlineKeyboardMarkup:
    """Country list for Play Credit sell — one button per country product.

    Audit fix (4 Dec 2026): the real sell rate is shown on each
    button (``prices`` maps product id -> sell_rate; without it the
    button shows the name only, as before). Play Credit rates are
    per-unit ("/unit"); package rates (Points/Stars/Coupons/PlayPass)
    are totals. Products with no rate are never passed in — the
    handlers filter them out, so an unset-rate country is no longer
    a tappable dead end."""
    prefix = "qsell:prod" if kind == "quick_sell" else "sell:prod"
    rows = []
    for i in range(0, len(products), 2):
        row = []
        for p in products[i:i + 2]:
            label = p.name
            if prices and p.id in prices:
                label += f" — {money_str(prices[p.id])} BDT"
                if per_unit:
                    label += "/unit"
            row.append(InlineKeyboardButton(text=label, callback_data=f"{prefix}:{p.id}"))
        rows.append(row)
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_method_keyboard(lang: str, methods: list, prefix: str,
                            last_method_id: int | None = None,
                            help_step: str | None = None) -> InlineKeyboardMarkup:
    """Payment method picker. When the user's last used method is known
    (smart batch 2 #27) it is marked ✅ so they can tap it again
    without thinking."""
    rows = [
        [InlineKeyboardButton(
            text=f"{'✅ ' if last_method_id == m.id else '💳 '}{m.name}",
            callback_data=f"{prefix}:m:{m.id}")]
        for m in methods
    ]
    if help_step:
        rows.append(_buy_help_row(lang, help_step))
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def orders_keyboard(lang: str, orders: list) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=f"{o.order_number} • {status_label(o.status, lang)}",
            callback_data=f"ord:view:{o.id}",
        )]
        for o in orders
    ]
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="nav:back"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_detail_keyboard(lang: str, order) -> InlineKeyboardMarkup:
    rows = []
    if order.status in ("pending", "under_review"):
        rows.append([InlineKeyboardButton(
            text=t("menu_cancel_order", lang),
            callback_data=f"ord:cancel:{order.id}",
        )])
    rows.append([
        InlineKeyboardButton(text=t("back", lang), callback_data="menu:orders"),
        InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def wallet_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=t("wallet_deposit", lang), callback_data="wallet:deposit"),
            InlineKeyboardButton(text=t("wallet_withdraw", lang), callback_data="wallet:withdraw"),
        ],
        [
            InlineKeyboardButton(text=t("wallet_setup", lang), callback_data="wallet:setup"),
        ],
        [
            InlineKeyboardButton(text=t("menu_tx_history", lang), callback_data="menu:txhistory"),
            InlineKeyboardButton(text=t("home", lang), callback_data="nav:home"),
        ],
    ])


def admin_keyboard(lang: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text=t("admin_users", lang), callback_data="admin:users"),
            InlineKeyboardButton(text=t("admin_orders", lang), callback_data="admin:orders"),
        ],
        [
            InlineKeyboardButton(text=t("admin_deposits", lang), callback_data="admin:deposits"),
            InlineKeyboardButton(text=t("admin_withdrawals", lang), callback_data="admin:withdrawals"),
        ],
        [
            InlineKeyboardButton(text=t("admin_products", lang), callback_data="admin:products"),
            InlineKeyboardButton(text=t("admin_payments", lang), callback_data="admin:paymethods"),
        ],
        [
            InlineKeyboardButton(text=t("admin_reports", lang), callback_data="admin:reports"),
            InlineKeyboardButton(text=t("admin_system", lang), callback_data="admin:system"),
        ],
        [InlineKeyboardButton(text=t("admin_free_accounts", lang), callback_data="admin:free_accounts")],
        [InlineKeyboardButton(text=t("admin_cancellations", lang), callback_data="admin:cancellations")],
        [InlineKeyboardButton(text=t("home", lang), callback_data="nav:home")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_order_keyboard(order_id: int, dm_url: str | None = None, dm_label: str = "💬 Message User") -> InlineKeyboardMarkup:
    rows: list = []
    if dm_url:
        rows.append([InlineKeyboardButton(text=dm_label, url=dm_url)])
    rows.append([
        InlineKeyboardButton(text="✅ Approve", callback_data=f"admin:ord:approve:{order_id}"),
        InlineKeyboardButton(text="❌ Reject", callback_data=f"admin:ord:reject:{order_id}"),
    ])
    rows.append([InlineKeyboardButton(text="⬅️ Orders", callback_data="admin:orders")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_request_keyboard(kind: str, req_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✅ Approve", callback_data=f"admin:{kind}:approve:{req_id}"),
            InlineKeyboardButton(text="❌ Reject", callback_data=f"admin:{kind}:reject:{req_id}"),
        ],
    ]
    if kind == "fa":
        # Free accounts: one-tap code request per code type (smart
        # batch 3 #30) and a wrong-password button (bot auto-asks for
        # a new password).
        rows.append([
            InlineKeyboardButton(text="🔢 OTP", callback_data=f"admin:{kind}:code:otp:{req_id}"),
            InlineKeyboardButton(text="📱 Yes", callback_data=f"admin:{kind}:code:approve:{req_id}"),
        ])
        rows.append([
            InlineKeyboardButton(text="🔑 Backup", callback_data=f"admin:{kind}:code:backup:{req_id}"),
            InlineKeyboardButton(text="❓ Other", callback_data=f"admin:{kind}:code:other:{req_id}"),
        ])
        rows.append([
            InlineKeyboardButton(text="❌ Password ভুল", callback_data=f"admin:{kind}:badpass:{req_id}"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)
